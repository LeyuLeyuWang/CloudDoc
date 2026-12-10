import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfWriter

from cloud_doc.errors import Problem
from cloud_doc.file_validation import validate_file
from cloud_doc.schemas import Invoice
from cloud_doc.services.bedrock_extractor import parse_output
from cloud_doc.validation import warnings_for
from ui.client import invoice_csv, can_poll

ROOT = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.mark.parametrize("path", sorted((ROOT / "invoices").glob("*")), ids=lambda p: p.name)
def test_labeled_fixtures(path):
    data = path.read_bytes()
    validate_file(
        data,
        {".png": "image/png", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}[path.suffix],
        len(data),
    )
    invoice = Invoice.model_validate_json((ROOT / "expected" / (path.stem + ".json")).read_bytes())
    warnings = warnings_for(invoice)
    if path.stem == "sample-06":
        assert warnings == ["TOTAL_MISMATCH"]
    if path.stem == "sample-02":
        assert warnings == []


@pytest.mark.parametrize("value", ["NaN", "Infinity", "2e900", "1.123456789", 1.1])
def test_bad_numbers(truth, value):
    with pytest.raises(ValidationError):
        Invoice.model_validate({**truth, "tax": value})


@pytest.mark.parametrize(
    "change",
    [
        {"extra": True},
        {"currency": "ZZZ"},
        {"invoice_date": "20260228"},
        {"line_items": [{}] * 101},
    ],
)
def test_schema_rejects(truth, change):
    with pytest.raises(ValidationError):
        Invoice.model_validate({**truth, **change})


def test_output(truth):
    def response(text, reason="end_turn"):
        return {"output": {"message": {"content": [{"text": text}]}}, "stopReason": reason}

    assert parse_output(response("```json\n" + json.dumps(truth) + "\n```")).total
    missing = dict(truth)
    del missing["tax"]
    for bad in (
        response("nonsense"),
        response(json.dumps(missing)),
        response(json.dumps(truth), "max_tokens"),
        response("x" * 102401),
        response("commentary " + json.dumps(truth)),
    ):
        with pytest.raises(Problem, match="invalid invoice"):
            parse_output(bad)


@pytest.mark.parametrize("pages,encrypted", [(6, False), (1, True)])
def test_pdf_limits(pages, encrypted):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    if encrypted:
        writer.encrypt("synthetic")
    out = BytesIO()
    writer.write(out)
    validate_rejected(out.getvalue(), "application/pdf")


def validate_rejected(data, mime):
    with pytest.raises(Problem):
        validate_file(data, mime, len(data))


def test_content_limits():
    validate_rejected(b"%PDF-broken", "application/pdf")
    validate_rejected((ROOT / "invoices/sample-02.png").read_bytes(), "image/jpeg")
    out = BytesIO()
    Image.new("1", (4000, 3100)).save(out, "PNG")
    validate_rejected(out.getvalue(), "image/png")


def test_warnings_and_export(truth):
    truth["vendor_name"] = "  =SUM(12)"
    truth["line_items"][0]["description"] = "@formula"
    truth["line_items"][0]["amount"] = "10"
    assert warnings_for(Invoice.model_validate(truth)) == [
        "SUBTOTAL_MISMATCH",
        "LINE_AMOUNT_MISMATCH",
    ]
    out = invoice_csv(truth)
    assert "'=SUM" in out and "'@formula" in out and "12.50" in out
    truth.update(vendor_name=None, total=None, currency=None)
    assert set(warnings_for(Invoice.model_validate(truth))) == {
        "MISSING_VENDOR_NAME",
        "MISSING_TOTAL",
        "MISSING_CURRENCY",
        "CURRENCY_CHECK_SKIPPED",
    }


@pytest.mark.parametrize(
    "status,now,expected",
    [
        ("PROCESSING", 119, True),
        ("PROCESSING", 120, False),
        ("UPLOAD_EXPIRED", 0, False),
        ("COMPLETED", 0, False),
        ("FAILED", 0, False),
    ],
)
def test_poll(status, now, expected):
    assert can_poll(status, 120, now) == expected
