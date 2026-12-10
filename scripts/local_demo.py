"""Run one bundled fixture in an isolated process with in-memory AWS services."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import boto3
from moto import mock_aws

from cloud_doc.handlers import api, worker
from cloud_doc.schemas import Invoice
from cloud_doc.services.bedrock_extractor import BedrockExtractor

ROOT = Path(__file__).resolve().parents[1] / "fixtures"


def run(filename):
    path = ROOT / "invoices" / filename
    if path not in (ROOT / "invoices").glob("sample-*"):
        raise ValueError("Select a bundled fixture.")
    data = path.read_bytes()
    mime = {".pdf": "application/pdf", ".png": "image/png", ".jpeg": "image/jpeg"}[path.suffix]
    truth = Invoice.model_validate_json((ROOT / "expected" / (path.stem + ".json")).read_bytes())
    with mock_aws():
        boto3.resource("dynamodb").create_table(
            TableName="demo-jobs",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
        )
        s3 = boto3.client("s3")
        bucket = "clouddoc-local-demo"
        s3.create_bucket(Bucket=bucket)
        s3.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
        sqs = boto3.client("sqs")
        queue = sqs.create_queue(QueueName="demo")["QueueUrl"]
        response = api.handler(
            {
                "routeKey": "POST /jobs",
                "body": json.dumps(
                    {"filename": filename, "content_type": mime, "size_bytes": len(data)}
                ),
            },
            None,
        )
        created = json.loads(response["body"])
        key = created["upload"]["fields"]["key"]
        version = s3.put_object(Bucket=bucket, Key=key, Body=data)["VersionId"]
        # Moto's notification shape varies by version. Supply the documented S3 envelope.
        record = {
            "eventSource": "aws:s3",
            "eventName": "ObjectCreated:Post",
            "s3": {"bucket": {"name": bucket}, "object": {"key": key, "versionId": version}},
        }
        sqs.send_message(QueueUrl=queue, MessageBody=json.dumps({"Records": [record]}))
        with patch.object(
            BedrockExtractor, "extract", return_value=(truth, {"model_id": "fixture-answer-key"})
        ):
            for message in sqs.receive_message(QueueUrl=queue, MaxNumberOfMessages=10)["Messages"]:
                event = {"Records": [{"messageId": message["MessageId"], "body": message["Body"]}]}
                if worker.handler(event, None)["batchItemFailures"]:
                    raise RuntimeError("Mock worker requested a retry")
        return json.loads(
            api.handler(
                {"routeKey": "GET /jobs/{job_id}", "pathParameters": {"job_id": created["job_id"]}},
                None,
            )["body"]
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "filename", choices=sorted(p.name for p in (ROOT / "invoices").glob("sample-*"))
    )
    args = parser.parse_args()
    # This script runs in a fresh process, including when launched by Streamlit.
    for key in list(os.environ):
        if key.startswith("AWS_"):
            del os.environ[key]
    os.environ.update(
        AWS_DEFAULT_REGION="us-east-1",
        AWS_ACCESS_KEY_ID="testing",
        AWS_SECRET_ACCESS_KEY="testing",
        AWS_EC2_METADATA_DISABLED="true",
        JOBS_TABLE="demo-jobs",
        UPLOAD_BUCKET="clouddoc-local-demo",
        BEDROCK_MODEL_ID="fixture-answer-key",
    )
    print(json.dumps(run(args.filename)))
