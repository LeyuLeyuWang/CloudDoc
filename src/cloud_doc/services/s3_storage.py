from contextlib import closing

from ..config import MAX_BYTES, UPLOAD_SECONDS
from ..errors import Problem


def presign(s3, job):
    mime = {"Content-Type": job["content_type"]}
    size = job["declared_size"]
    post = s3.generate_presigned_post(
        Bucket=job["bucket"],
        Key=job["object_key"],
        Fields=mime,
        Conditions=[mime, ["content-length-range", size, size]],
        ExpiresIn=UPLOAD_SECONDS,
    )
    return {**post, "expires_in": UPLOAD_SECONDS}


def read_version(s3, obj):
    response = s3.get_object(Bucket=obj.bucket, Key=obj.key, VersionId=obj.version)
    with closing(response["Body"]) as body:
        if response["ContentLength"] > MAX_BYTES:
            raise Problem("FILE_TOO_LARGE", "File exceeds 3 MiB.")
        return body.read(MAX_BYTES + 1)
