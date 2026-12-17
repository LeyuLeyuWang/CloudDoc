import os
from datetime import UTC, datetime

import boto3
from botocore.config import Config

MAX_BYTES = 3 * 1024 * 1024
MIME_EXT = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpeg"}
UPLOAD_SECONDS = 300
LEASE_SECONDS = 150
TERMINAL = {"COMPLETED", "FAILED"}


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def client(service):
    return boto3.client(
        service,
        config=Config(
            signature_version="s3v4" if service == "s3" else "v4",
            # New buckets can redirect global POSTs before DNS propagation completes.
            s3={"addressing_style": "virtual"} if service == "s3" else None,
            connect_timeout=5,
            read_timeout=45 if service == "bedrock-runtime" else 5,
            retries={"total_max_attempts": 1},
        ),
    )


def jobs_table():
    return boto3.resource(
        "dynamodb",
        config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}),
    ).Table(os.environ["JOBS_TABLE"])
