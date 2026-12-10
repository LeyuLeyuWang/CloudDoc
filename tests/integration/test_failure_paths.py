import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from cloud_doc.handlers import dlq, worker
from cloud_doc.services.jobs import Jobs
from ui.client import ApiClient


def notification():
    job_id = str(uuid4())
    record = {
        "eventSource": "aws:s3",
        "eventName": "ObjectCreated:Post",
        "s3": {
            "bucket": {"name": "clouddoc-test"},
            "object": {"key": f"uploads/{job_id}/source.png", "versionId": "v1"},
        },
    }
    return {"Records": [{"messageId": "m1", "body": json.dumps({"Records": [record]})}]}


def test_unknown_job_skips_model(cloud, monkeypatch):
    model = Mock()
    monkeypatch.setattr(worker.BedrockExtractor, "extract", model)
    assert worker.handler(notification(), None) == {"batchItemFailures": []}
    model.assert_not_called()


@pytest.mark.parametrize("module,method", [(dlq, "exhaust"), (worker, "claim")])
def test_db_outage_retries_without_sensitive_logs(cloud, monkeypatch, capsys, module, method):
    error = ClientError(
        {"Error": {"Code": "ServiceUnavailable", "Message": "private data"}}, "UpdateItem"
    )
    monkeypatch.setattr(Jobs, method, Mock(side_effect=error))
    assert module.handler(notification(), None) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert "private data" not in capsys.readouterr().out


def test_client_signs_with_session_token(cloud, monkeypatch):
    monkeypatch.setenv("CLOUDDOC_API_URL", "https://demo.execute-api.us-east-1.amazonaws.com/dev")
    response = Mock(status_code=201)
    response.json.return_value = {"job_id": "example"}
    request = Mock(return_value=response)
    monkeypatch.setattr("ui.client.requests.request", request)
    assert ApiClient().create("sample.pdf", "application/pdf", b"sample") == {"job_id": "example"}
    headers = request.call_args.kwargs["headers"]
    assert "/us-east-1/execute-api/aws4_request" in headers["Authorization"]
    assert headers["X-Amz-Security-Token"]
