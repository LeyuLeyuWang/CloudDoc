import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from scripts.cleanup import empty_bucket
from scripts.evaluate import evaluate
from ui.client import ApiClient, ClientError, safe_text

ROOT = Path(__file__).resolve().parents[2]


def test_evaluation_counts_absent_invalid_and_failed(tmp_path, truth):
    (tmp_path / "sample-01.json").write_text(json.dumps({"status": "COMPLETED", "result": truth}))
    (tmp_path / "sample-02.json").write_text('{"status":"FAILED"}')
    (tmp_path / "sample-03.json").write_text("bad")
    result = evaluate(tmp_path)
    assert result["documents"] == 10
    assert result["header_accuracy"]["matches"] == 7
    assert result["schema_valid"]["rate"] == result["completion"]["rate"] == 0.1
    assert result["document_exact"]["matches"] == 1


def test_cleanup_removes_versions_and_markers_until_empty():
    s3 = Mock()
    obj = {"Key": "invoice", "VersionId": "v1"}
    marker = {"Key": "invoice", "VersionId": "v2"}
    s3.list_object_versions.side_effect = [{"Versions": [obj]}, {"DeleteMarkers": [marker]}, {}]
    s3.delete_objects.return_value = {}
    empty_bucket(s3, "stack-bucket", "owner")
    assert [call.kwargs["Delete"]["Objects"] for call in s3.delete_objects.call_args_list] == [
        [obj],
        [marker],
    ]
    assert all(
        call.kwargs["ExpectedBucketOwner"] == "owner" for call in s3.delete_objects.call_args_list
    )


def test_upload_errors(monkeypatch):
    response = Mock(status_code=403)
    post = Mock(return_value=response)
    monkeypatch.setattr("ui.client.requests.post", post)
    with pytest.raises(ClientError, match="403"):
        ApiClient.upload(
            {"url": "https://example.test", "fields": {"key": "exact"}},
            "a.pdf",
            "application/pdf",
            b"x",
        )
    assert post.call_args.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("text", ["=x", " +x", "-x", "@x", "\ttext", "\rtext"])
def test_csv_control_prefix(text):
    assert safe_text(text).startswith("'")


def test_offline_streamlit_session(monkeypatch):
    monkeypatch.delenv("CLOUDDOC_API_URL", raising=False)
    app = AppTest.from_file(str(ROOT / "ui/app.py"), default_timeout=60).run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.text[0].value == "COMPLETED" and app.json
    assert len(app.get("download_button")) == 2
    app.selectbox[0].select("sample-06.pdf").run()
    app.button[0].click().run()
    assert len(app.session_state["jobs"]) == 2 and app.warning
