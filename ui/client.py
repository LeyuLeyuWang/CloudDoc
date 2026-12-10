import csv
import io
import json
import os
import time
from urllib.parse import urlsplit

import boto3
import requests
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from cloud_doc.config import TERMINAL
from cloud_doc.schemas import Invoice


class ClientError(Exception):
    pass


class ApiClient:
    def __init__(self):
        self.base = os.environ["CLOUDDOC_API_URL"].rstrip("/")
        url = urlsplit(self.base)
        if url.scheme != "https" or not url.hostname or url.username or url.query or url.fragment:
            raise ClientError("Configure an HTTPS API Gateway stage URL.")
        self.session = boto3.Session()
        self.region = os.environ.get("AWS_REGION") or self.session.region_name or "us-east-1"

    def request(self, method, path, payload=None):
        url = self.base + path
        data = json.dumps(payload).encode() if payload is not None else None
        request = AWSRequest(
            method=method, url=url, data=data, headers={"Content-Type": "application/json"}
        )
        credentials = self.session.get_credentials()
        if not credentials:
            raise ClientError("Sign in to the configured AWS profile.")
        SigV4Auth(credentials.get_frozen_credentials(), "execute-api", self.region).add_auth(
            request
        )
        response = requests.request(
            method, url, data=data, headers=dict(request.headers), timeout=12, allow_redirects=False
        )
        if not 200 <= response.status_code < 300:
            try:
                code = response.json()["error"]["code"]
            except (ValueError, KeyError, TypeError):
                code = "API_REQUEST_FAILED"
            raise ClientError(f"API returned {response.status_code} ({code}).")
        return response.json()

    def create(self, name, mime, data):
        return self.request(
            "POST", "/jobs", {"filename": name, "content_type": mime, "size_bytes": len(data)}
        )

    def get(self, job_id):
        return self.request("GET", "/jobs/" + job_id)

    @staticmethod
    def upload(post, name, mime, data):
        response = requests.post(
            post["url"],
            data=post["fields"],
            files={"file": (name, data, mime)},
            timeout=20,
            allow_redirects=False,
        )
        if response.status_code not in (200, 201, 204):
            raise ClientError(f"S3 returned {response.status_code}. Create a new job to retry.")


def can_poll(status, deadline, now=None):
    return (
        status not in TERMINAL | {"UPLOAD_EXPIRED"}
        and (time.monotonic() if now is None else now) < deadline
    )


def safe_text(value):
    if not value:
        return ""
    if value.lstrip().startswith(("=", "+", "-", "@")) or ord(value[0]) < 32:
        return "'" + value
    return value


def invoice_csv(result):
    invoice = Invoice.model_validate(result)
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    header = [
        "invoice_number",
        "vendor_name",
        "invoice_date",
        "currency",
        "subtotal",
        "tax",
        "total",
    ]
    writer.writerow(header + ["description", "quantity", "unit_price", "amount"])
    values = [getattr(invoice, k) for k in header]
    values = [safe_text(v) if isinstance(v, str) else v for v in values]
    for item in invoice.line_items or [None]:
        line = (
            [safe_text(item.description), item.quantity, item.unit_price, item.amount]
            if item
            else [""] * 4
        )
        writer.writerow(values + line)
    return out.getvalue()
