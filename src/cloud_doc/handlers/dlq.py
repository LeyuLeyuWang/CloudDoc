import os

from ..config import jobs_table
from ..logging_utils import log
from ..services.jobs import Jobs
from .events import batch


def handler(event, context):
    jobs = Jobs(jobs_table())

    def finalize(obj):
        if jobs.exhaust(obj):
            log("failed", job_id=obj.job_id, error_code="RETRY_EXHAUSTED")

    return batch(event, os.environ["UPLOAD_BUCKET"], finalize, finalizer=True)
