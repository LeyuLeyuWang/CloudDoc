import os
from time import monotonic

from botocore.exceptions import BotoCoreError, ClientError

from ..config import client, jobs_table
from ..errors import Problem, Retry
from ..file_validation import validate_file
from ..logging_utils import log
from ..services.bedrock_extractor import BedrockExtractor
from ..services.jobs import Jobs
from ..services.s3_storage import read_version
from ..validation import warnings_for
from .events import batch


def process(obj, jobs, s3, extractor):
    job = jobs.claim(obj)
    if not job:
        log("ignored_notification", job_id=obj.job_id)
        return
    started = monotonic()
    try:
        data = read_version(s3, obj)
        validate_file(data, job["content_type"], job["declared_size"])
        invoice, metrics = extractor.extract(data, job["content_type"])
    except Problem as exc:
        failure = exc.error
    except (ClientError, BotoCoreError) as exc:
        code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else "TRANSPORT"
        if code in {
            "AccessDenied",
            "AccessDeniedException",
            "UnauthorizedException",
            "ValidationException",
            "ResourceNotFoundException",
            "NoSuchVersion",
            "NoSuchKey",
        }:
            failure = {
                "code": "DEPENDENCY_CONFIGURATION",
                "message": "Check configured resources and model access.",
            }
        else:
            jobs.finish(job, "RETRY_PENDING")
            log(
                "dependency_retry", job_id=obj.job_id, attempt=int(job["attempts"]), error_code=code
            )
            raise Retry from None
    else:
        warnings = warnings_for(invoice)
        jobs.finish(
            job,
            "COMPLETED",
            result=invoice.model_dump(mode="json"),
            metrics=metrics,
            warnings=warnings,
            review_required=bool(warnings),
            prompt_version="invoice_v1",
            schema_version="1",
        )
        log(
            "completed",
            job_id=obj.job_id,
            attempt=int(job["attempts"]),
            duration_ms=int((monotonic() - started) * 1000),
            metrics=metrics,
        )
        return
    jobs.finish(job, "FAILED", error=failure)
    log("failed", job_id=obj.job_id, attempt=int(job["attempts"]), error_code=failure["code"])


def handler(event, context):
    jobs = Jobs(jobs_table())
    s3 = client("s3")
    extractor = BedrockExtractor(client("bedrock-runtime"), os.environ["BEDROCK_MODEL_ID"])
    return batch(event, os.environ["UPLOAD_BUCKET"], lambda obj: process(obj, jobs, s3, extractor))
