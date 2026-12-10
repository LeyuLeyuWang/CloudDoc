import time
from uuid import uuid4

from botocore.exceptions import ClientError

from ..config import LEASE_SECONDS, MIME_EXT, TERMINAL, UPLOAD_SECONDS, timestamp
from ..errors import Retry


def conditional_conflict(exc):
    return exc.response["Error"]["Code"] == "ConditionalCheckFailedException"


class Jobs:
    def __init__(self, table, clock=time.time):
        self.table = table
        self.clock = clock

    def create(self, filename, mime, size, bucket):
        now = int(self.clock())
        job_id = str(uuid4())
        job = dict(
            job_id=job_id,
            filename=filename,
            content_type=mime,
            declared_size=size,
            bucket=bucket,
            object_key=f"uploads/{job_id}/source.{MIME_EXT[mime]}",
            status="WAITING_UPLOAD",
            created_at=timestamp(now),
            updated_at=timestamp(now),
            attempts=0,
            upload_expires_at=now + UPLOAD_SECONDS,
            expires_at=now + 7 * 86400,
        )
        self.table.put_item(Item=job, ConditionExpression="attribute_not_exists(job_id)")
        return job

    def get(self, job_id):
        return self.table.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item")

    def claim(self, obj):
        now = int(self.clock())
        try:
            return self.table.update_item(
                Key={"job_id": obj.job_id},
                ConditionExpression=(
                    "attribute_exists(job_id) AND #b=:bucket AND object_key=:key "
                    "AND (attribute_not_exists(object_version_id) OR object_version_id=:version) "
                    "AND (#s IN (:waiting,:retry) OR (#s=:processing AND lease_until<=:now))"
                ),
                UpdateExpression=(
                    "SET #s=:processing, object_version_id=:version, claim_token=:token, "
                    "lease_until=:lease, updated_at=:updated ADD attempts :one"
                ),
                ExpressionAttributeNames={"#b": "bucket", "#s": "status"},
                ExpressionAttributeValues={
                    ":bucket": obj.bucket,
                    ":key": obj.key,
                    ":version": obj.version,
                    ":waiting": "WAITING_UPLOAD",
                    ":retry": "RETRY_PENDING",
                    ":processing": "PROCESSING",
                    ":now": now,
                    ":lease": now + LEASE_SECONDS,
                    ":token": str(uuid4()),
                    ":one": 1,
                    ":updated": timestamp(now),
                },
                ReturnValues="ALL_NEW",
            )["Attributes"]
        except ClientError as exc:
            if not conditional_conflict(exc):
                raise
        if self.eligible(obj):
            raise Retry("Concurrent claim")
        return None

    def eligible(self, obj):
        job = self.get(obj.job_id)
        return (
            job
            and job["status"] not in TERMINAL
            and job["bucket"] == obj.bucket
            and job["object_key"] == obj.key
            and job.get("object_version_id", obj.version) == obj.version
        )

    def finish(self, job, status, **fields):
        changes = {"status": status, "updated_at": timestamp(self.clock()), **fields}
        names = {f"#f{i}": key for i, key in enumerate(changes)}
        values = {f":v{i}": value for i, value in enumerate(changes.values())}
        assignments = ", ".join(f"#f{i}=:v{i}" for i in range(len(changes)))
        self.table.update_item(
            Key={"job_id": job["job_id"]},
            ConditionExpression=(
                "claim_token=:token AND object_version_id=:version "
                "AND #f0=:processing AND lease_until>:now"
            ),
            UpdateExpression=f"SET {assignments} REMOVE lease_until, claim_token",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues={
                **values,
                ":token": job["claim_token"],
                ":version": job["object_version_id"],
                ":processing": "PROCESSING",
                ":now": int(self.clock()),
            },
        )

    def exhaust(self, obj):
        now = int(self.clock())
        try:
            self.table.update_item(
                Key={"job_id": obj.job_id},
                ConditionExpression=(
                    "attribute_exists(job_id) AND #b=:bucket AND object_key=:key "
                    "AND (attribute_not_exists(object_version_id) OR object_version_id=:version) "
                    "AND (#s IN (:waiting,:retry) OR (#s=:processing AND lease_until<=:now))"
                ),
                UpdateExpression=(
                    "SET #s=:failed, updated_at=:updated, #err=:error, object_version_id=:version "
                    "REMOVE claim_token, lease_until"
                ),
                ExpressionAttributeNames={"#b": "bucket", "#s": "status", "#err": "error"},
                ExpressionAttributeValues={
                    ":bucket": obj.bucket,
                    ":key": obj.key,
                    ":version": obj.version,
                    ":waiting": "WAITING_UPLOAD",
                    ":retry": "RETRY_PENDING",
                    ":processing": "PROCESSING",
                    ":now": now,
                    ":failed": "FAILED",
                    ":updated": timestamp(now),
                    ":error": {
                        "code": "RETRY_EXHAUSTED",
                        "message": "Processing retries were exhausted.",
                    },
                },
            )
            return True
        except ClientError as exc:
            if not conditional_conflict(exc):
                raise
        if self.eligible(obj):
            raise Retry("Worker may still own the job")
        return False
