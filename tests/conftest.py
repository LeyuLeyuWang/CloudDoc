import json
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def truth():
    return json.loads((ROOT / "fixtures/expected/sample-01.json").read_text())


@pytest.fixture
def cloud(monkeypatch):
    for key, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_EC2_METADATA_DISABLED": "true",
        "JOBS_TABLE": "jobs",
        "UPLOAD_BUCKET": "clouddoc-test",
        "BEDROCK_MODEL_ID": "mock",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        table = boto3.resource("dynamodb").create_table(
            TableName="jobs",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
        )
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket="clouddoc-test")
        s3.put_bucket_versioning(
            Bucket="clouddoc-test", VersioningConfiguration={"Status": "Enabled"}
        )
        yield table, s3
