import base64
import json
import os
import time
from decimal import Decimal
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError

from ..config import MAX_BYTES, MIME_EXT, client, jobs_table
from ..errors import Problem
from ..logging_utils import log
from ..services.jobs import Jobs
from ..services.s3_storage import presign


def request_fields(event):
    try:
        body = event["body"]
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True)
        data = json.loads(body)
        name, mime, size = (data[k] for k in ("filename", "content_type", "size_bytes"))
    except (KeyError, TypeError, ValueError):
        raise Problem(
            "INVALID_REQUEST", "Expected a JSON object with filename, content_type and size_bytes."
        ) from None
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 255 or not name.isprintable():
        raise Problem("INVALID_FILENAME", "Provide a printable filename of up to 255 characters.")
    if not isinstance(mime, str) or mime not in MIME_EXT:
        raise Problem("UNSUPPORTED_TYPE", "Choose PDF, PNG or JPEG.", 415)
    if type(size) is not int or size < 1:
        raise Problem("INVALID_SIZE", "Provide a positive integer size.")
    if size > MAX_BYTES:
        raise Problem("FILE_TOO_LARGE", "File exceeds 3 MiB.", 413)
    return name.strip(), mime, size


def public_job(job, now):
    keys = (
        "job_id",
        "filename",
        "status",
        "created_at",
        "updated_at",
        "attempts",
        "result",
        "warnings",
        "review_required",
        "error",
        "metrics",
    )
    view = {k: job[k] for k in keys if k in job}
    if job["status"] == "WAITING_UPLOAD" and job["upload_expires_at"] <= now:
        view["status"] = "UPLOAD_EXPIRED"
    return view


def json_number(value):
    if isinstance(value, Decimal) and value == value.to_integral_value():
        return int(value)
    raise TypeError


def handler(event, context):
    try:
        route = event.get("routeKey")
        if route == "POST /jobs":
            fields = request_fields(event)
            job = Jobs(jobs_table()).create(*fields, os.environ["UPLOAD_BUCKET"])
            body = {
                "job_id": job["job_id"],
                "status": job["status"],
                "upload": presign(client("s3"), job),
                "status_path": "/jobs/" + job["job_id"],
            }
            status = 201
            log("job_created", job_id=job["job_id"])
        elif route == "GET /jobs/{job_id}":
            try:
                job_id = str(UUID((event.get("pathParameters") or {})["job_id"]))
            except (ValueError, KeyError, TypeError, AttributeError):
                raise Problem("INVALID_ID", "Provide a valid job UUID.") from None
            job = Jobs(jobs_table()).get(job_id)
            if job is None:
                raise Problem("NOT_FOUND", "Job does not exist.", 404)
            body, status = public_job(job, time.time()), 200
        else:
            raise Problem("NOT_FOUND", "Route does not exist.", 404)
    except Problem as exc:
        body, status = {"error": exc.error}, exc.status
    except (ClientError, BotoCoreError):
        body, status = (
            {"error": {"code": "DEPENDENCY_ERROR", "message": "Service unavailable."}},
            503,
        )
    except Exception:
        body, status = {"error": {"code": "INTERNAL_ERROR", "message": "Request failed."}}, 500
    if status >= 400:
        log("api_error", error_code=body["error"]["code"])
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body, default=json_number),
    }
