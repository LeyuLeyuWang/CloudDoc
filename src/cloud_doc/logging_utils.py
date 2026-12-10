import json


def log(event, *, job_id=None, attempt=None, duration_ms=None, error_code=None, metrics=None):
    # Only callers' operational fields enter logs. Never log AWS exception messages.
    values = dict(
        event=event,
        job_id=job_id,
        attempt=attempt,
        duration_ms=duration_ms,
        error_code=error_code,
        metrics=metrics,
    )
    print(json.dumps({k: v for k, v in values.items() if v is not None}, default=str))
