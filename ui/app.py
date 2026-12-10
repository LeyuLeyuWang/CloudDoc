import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests
import streamlit as st
from botocore.exceptions import BotoCoreError

from ui.client import ApiClient, ClientError, can_poll, invoice_csv

st.set_page_config(page_title="CloudDoc", layout="centered")
st.title("CloudDoc")
st.caption("Invoice extraction · PDF, PNG or JPEG · 3 MiB per file")
jobs = st.session_state.setdefault("jobs", {})
deadlines = st.session_state.setdefault("deadlines", {})
live = bool(os.getenv("CLOUDDOC_API_URL"))
if live:
    try:
        client = ApiClient()
    except (ClientError, BotoCoreError):
        st.error("Check the API URL, region and signed-in AWS profile.")
        st.stop()
    file = st.file_uploader("Synthetic invoice", type=["pdf", "png", "jpg", "jpeg"])
else:
    st.info("Offline demo uses mocked AWS services and the selected invoice’s answer key.")
    root = Path(__file__).resolve().parents[1]
    fixture = st.selectbox(
        "Synthetic fixture", sorted(p.name for p in (root / "fixtures/invoices").glob("sample-*"))
    )
    if st.button("Process fixture"):
        command = [sys.executable, "-m", "scripts.local_demo", fixture]
        with st.spinner("Processing fixture"):
            result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=60)
        if result.returncode:
            st.error(
                "Offline processing failed. Check that the development dependencies are installed."
            )
        else:
            job = json.loads(result.stdout.splitlines()[-1])
            jobs[job["job_id"]] = job
            st.session_state["selected"] = job["job_id"]
if live and st.button("Submit invoice", disabled=file is None):
    try:
        data = file.getvalue()
        if not 0 < len(data) <= 3 * 1024 * 1024:
            raise ClientError("Choose a file between 1 byte and 3 MiB.")
        created = client.create(file.name, file.type, data)
        job_id = created["job_id"]
        jobs[job_id] = {"filename": file.name, "status": "WAITING_UPLOAD"}
        st.session_state["selected"] = job_id
        client.upload(created["upload"], file.name, file.type, data)
        deadlines[job_id] = time.monotonic() + 120
    except ClientError as exc:
        st.error(str(exc))
    except (requests.RequestException, BotoCoreError):
        st.error(
            "Request failed. Check the connection and profile. Submit a new job if upload failed."
        )
if jobs:
    selected = st.selectbox(
        "Session jobs",
        list(reversed(jobs)),
        key="selected",
        format_func=lambda j: f"{jobs[j]['filename']} · {j[:8]}",
    )
    job = jobs[selected]
    deadline = deadlines.get(selected, 0)
    refresh = live and st.button("Refresh status")
    if live and (refresh or can_poll(job["status"], deadline)):
        try:
            job = jobs[selected] = client.get(selected)
        except (ClientError, requests.RequestException, BotoCoreError):
            st.error("Could not refresh status. Check the connection and refresh manually.")
            deadlines[selected] = 0
            st.stop()
    st.text(job["status"])
    if job.get("review_required"):
        st.warning("Review required · " + ", ".join(job["warnings"]))
    if job.get("error"):
        st.text(job["error"]["message"])
    if job["status"] == "UPLOAD_EXPIRED":
        st.info("Upload expired. Submit a new job.")
    if result := job.get("result"):
        st.json(result)
        st.download_button(
            "Download JSON", json.dumps(result, indent=2), f"{selected}.json", "application/json"
        )
        st.download_button("Download CSV", invoice_csv(result), f"{selected}.csv", "text/csv")
    elif can_poll(job["status"], deadline):
        time.sleep(min(2.5, max(0, deadline - time.monotonic())))
        st.rerun()
