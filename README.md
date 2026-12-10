# CloudDoc V1.0

CloudDoc extracts structured invoice fields from synthetic PDFs, PNGs and JPEGs. A local Streamlit client submits jobs, displays validation warnings, and exports JSON and CSV. The deployed pipeline uses an IAM-authenticated HTTP API and asynchronous workers. A local demo runs the handlers against in-memory services.

```mermaid
flowchart LR
  UI[Streamlit] -->|SigV4 create or query| API[HTTP API + API Lambda]
  API --> DB[(DynamoDB)]
  API -->|5-minute POST policy| UI
  UI -->|direct upload| S3[(Versioned S3)]
  S3 --> Q[SQS]
  Q --> W[Worker]
  W -->|read bound version| S3
  W -->|Converse| B[Bedrock]
  W --> DB
  Q -->|redrive| D[DLQ]
  D --> F[Failure finalizer]
  F --> DB
```

## Run locally

Use Python 3.12. From the repository root create and activate a virtual environment.

| PowerShell | Bash or zsh |
|---|---|
| `python -m venv .venv` | `python3.12 -m venv .venv` |
| `.\.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

The remaining commands work in both shells.

```sh
python -m pip install -e ".[dev,ui]"
python -m pytest -q
ruff check .
python -m scripts.local_demo sample-01.pdf
streamlit run ui/app.py
```

With `CLOUDDOC_API_URL` unset, select a bundled fixture and click **Process fixture**. Try sample 06 to see a discount produce a review warning. Offline mode simulates delivery and supplies the labeled answer in place of inference. Each submission has an independent Moto environment. The Streamlit session retains completed jobs and exports. No AWS sign-in is needed.

## Deploy and use the AWS pipeline

Install AWS CLI v2, SAM CLI and a Docker engine with Linux containers. From the root run the local checks below.

```sh
sam validate --lint --region us-east-1
sam build --use-container
```

Review [the runbook](docs/runbook.md) before deployment. It covers model access, data routing, budgets, the caller's IAM policy, pause controls, smoke tests and resource cleanup. After approval and budget review, sign in with your development profile and run the following.

```sh
aws sso login --profile clouddoc-dev
aws sts get-caller-identity --profile clouddoc-dev
sam deploy --guided --profile clouddoc-dev --region us-east-1
```

Use stack name `clouddoc-dev`, stage `dev`, a globally unique bucket name, a verified model/profile ID, and the exact ARNs used by that model. The stack outputs the API URL including its stage. Configure the trusted caller's profile before starting Streamlit.

| PowerShell | Bash or zsh |
|---|---|
| `$env:CLOUDDOC_API_URL = '<ApiUrl output>'` | `export CLOUDDOC_API_URL='<ApiUrl output>'` |
| `$env:AWS_PROFILE = 'clouddoc-dev'` | `export AWS_PROFILE='clouddoc-dev'` |
| `$env:AWS_REGION = 'us-east-1'` | `export AWS_REGION='us-east-1'` |

Run `streamlit run ui/app.py`. Select a synthetic invoice and click **Submit invoice**. The upload goes directly to S3. Automatic polling stops after two minutes. Refresh manually for a delayed job or submit a new job after upload expiry. Use only synthetic or redacted documents.

## Code map

| Path | Responsibility |
|---|---|
| `src/cloud_doc/handlers/` | HTTP contract, SQS record handling and final failure |
| `src/cloud_doc/services/` | DynamoDB conditions, versioned storage, Bedrock request and response |
| `src/cloud_doc/{schemas,validation,file_validation}.py` | Typed extraction, business warnings and file limits |
| `ui/` | Signed HTTP requests, session jobs and exports |
| `template.yaml` | SAM resources, per-function roles, bounded queues and alarms |
| `tests/` | Unit, Streamlit and mocked integration tests |
| `fixtures/`, `scripts/` | Synthetic inputs, labels, evaluation, smoke tests and cleanup |

## Operating limits and verification

A single trusted developer can read all jobs. Each upload is limited to 3 MiB, five PDF pages or a single image up to 12 MP and 8000 pixels per dimension. Each worker claim can make one inference with at most 2048 output tokens. A conditional write protects terminal results. A crash after successful inference can incur another charge on retry. Conditional retries, IAM boundaries and the status machine are explained in [architecture.md](docs/architecture.md).

Seven-day data retention, on-demand DynamoDB, concurrency limits and short log retention bound ordinary usage. Bedrock, storage, requests, logs, metrics and alarms can incur charges. Budget notifications can arrive after spending occurs. Check actual account pricing and credits before deployment. [AWS pricing](https://aws.amazon.com/pricing/) · [Bedrock pricing](https://aws.amazon.com/bedrock/pricing/)

Run `python -m scripts.smoke_test` and `python -m scripts.cleanup` for offline dry runs. The [evaluation and demonstration report](docs/evaluation.md) defines metrics and records the status of live verification. Real deployment, IAM enforcement, event delivery and model accuracy require an authorized account run.
