"""Score a directory of saved API job responses or exported invoice JSON files."""

import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from cloud_doc.schemas import Invoice
from cloud_doc.validation import warnings_for

EXPECTED = Path(__file__).resolve().parents[1] / "fixtures" / "expected"


def normalized(key, value):
    return " ".join(value.casefold().split()) if key == "vendor_name" and value else value


def evaluate(predictions, expected=EXPECTED):
    cases = sorted(expected.glob("*.json"))
    if not cases:
        raise ValueError("Expected at least one labeled invoice")
    correct = fields = exact = valid = completed = reviews = lines = 0
    measurements = []
    for path in cases:
        truth = Invoice.model_validate_json(path.read_bytes())
        header = truth.model_dump(exclude={"line_items"})
        fields += sum(v is not None for v in header.values())
        try:
            saved = json.loads((predictions / path.name).read_bytes())
            if not isinstance(saved, dict):
                continue
            job = "status" in saved
            if job:
                measurements.append(
                    {
                        k: saved[k]
                        for k in ("job_id", "status", "attempts", "metrics", "elapsed_seconds")
                        if k in saved
                    }
                )
                if saved["status"] != "COMPLETED":
                    continue
                completed += 1
            invoice = Invoice.model_validate(saved["result"] if job else saved)
            if len(invoice.model_dump_json().encode()) > 100 * 1024:
                continue
        except (FileNotFoundError, KeyError, ValueError, ValidationError):
            continue
        valid += 1
        if not job:
            completed += 1
        reviews += bool(saved.get("review_required", bool(warnings_for(invoice))))
        matches = {
            k: normalized(k, getattr(invoice, k)) == normalized(k, v) for k, v in header.items()
        }
        correct += sum(matches[k] for k, v in header.items() if v is not None)
        equal_lines = invoice.line_items == truth.line_items
        lines += equal_lines
        exact += all(matches.values()) and equal_lines

    def score(n, d):
        return {"matches": n, "denominator": d, "rate": n / d if d else None}

    n = len(cases)
    return {
        "documents": n,
        "header_accuracy": score(correct, fields),
        "document_exact": score(exact, n),
        "schema_valid": score(valid, n),
        "line_items_exact": score(lines, n),
        "completion": score(completed, n),
        "review_required": score(reviews, valid),
        "measurements": measurements,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("predictions", type=Path)
    cli.add_argument("--expected", type=Path, default=EXPECTED)
    args = cli.parse_args()
    print(json.dumps(evaluate(args.predictions, args.expected), indent=2))
