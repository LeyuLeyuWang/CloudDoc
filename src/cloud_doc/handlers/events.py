import json
import re
from dataclasses import dataclass
from urllib.parse import unquote_plus
from uuid import UUID

from ..logging_utils import log


@dataclass(frozen=True)
class ObjectVersion:
    job_id: str
    bucket: str
    key: str
    version: str


def parse(record, bucket):
    if record["eventSource"] != "aws:s3" or not record["eventName"].startswith("ObjectCreated:"):
        raise ValueError
    s3 = record["s3"]
    obj = s3["object"]
    key = unquote_plus(obj["key"])
    match = re.fullmatch(r"uploads/([0-9a-f-]{36})/source\.(pdf|png|jpeg)", key)
    if not match or str(UUID(match[1])) != match[1] or s3["bucket"]["name"] != bucket:
        raise ValueError
    version = obj["versionId"]
    if not isinstance(version, str) or not version or version == "null":
        raise ValueError
    return ObjectVersion(match[1], bucket, key, version)


def batch(event, bucket, process, *, finalizer=False):
    failures = []
    for message in event["Records"]:
        failed = False
        try:
            body = json.loads(message["body"])
            if body.get("Event") == "s3:TestEvent":
                continue
            records = body["Records"]
            if not isinstance(records, list) or not records:
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError):
            log("malformed_notification")
            records = []
            failed = not finalizer
        for record in records:
            try:
                obj = parse(record, bucket)
            except (ValueError, TypeError, KeyError, AttributeError):
                log("malformed_record")
                failed |= not finalizer
                continue
            try:
                process(obj)
            except Exception:
                log("finalizer_retry" if finalizer else "processing_retry", job_id=obj.job_id)
                failed = True
        if failed:
            failures.append({"itemIdentifier": message["messageId"]})
    return {"batchItemFailures": failures}
