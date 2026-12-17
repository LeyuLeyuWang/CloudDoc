# CloudDoc · Serverless Invoice Processing on AWS

[![Offline checks](https://github.com/LeyuLeyuWang/CloudDoc/actions/workflows/ci.yml/badge.svg)](https://github.com/LeyuLeyuWang/CloudDoc/actions/workflows/ci.yml)

CloudDoc turns PDF, PNG and JPEG invoices into structured JSON and CSV. Upload an invoice in Streamlit, review the extracted fields and see which amounts need a second look. Amazon Nova Lite reads the document through Amazon Bedrock. Python checks the arithmetic using `Decimal` and flags missing or inconsistent values for review.

[Run the offline demo](#run-locally) · [Explore the architecture](docs/architecture.md) · [Read the evaluation](docs/evaluation.md) · [Deployment guide](docs/runbook.md)

## Live AWS result

On December 16, 2026, CloudDoc processed [a synthetic PDF invoice](fixtures/invoices/sample-01.pdf) in `us-east-2`. All seven header fields and the full line item matched the [expected JSON](fixtures/expected/sample-01.json). The extracted subtotal of $25.00 plus $2.00 tax matched the $27.00 total.

| Measurement | Single PDF run |
|---|---:|
| Job creation through result retrieval, including polling | 8.58 s |
| Bedrock inference | 2.26 s |
| Input / output tokens | 1,905 / 119 |
| Worker retries | 0 |

These timings describe one successful run. The repository includes **10 labeled invoices** and **57 automated tests** covering validation, concurrent processing, retry handling and the offline UI.

## Architecture

```mermaid
flowchart LR
  UI[Streamlit] -->|SigV4 create or query| API[API Gateway + Lambda]
  API --> DB[(DynamoDB)]
  API -->|5-minute POST policy| UI
  UI -->|direct upload| S3[(Versioned S3)]
  S3 --> Q[SQS]
  Q --> W[Worker]
  W -->|read bound version| S3
  W -->|Converse| B[Bedrock · Nova Lite]
  W --> DB
  Q -->|redrive| D[DLQ]
  D --> F[Failure finalizer]
  F --> DB
```

### How the pipeline handles failures

- **Direct uploads.** The API returns a five-minute S3 POST policy restricted to one key, content type and file size. The worker checks the actual file before calling Bedrock.
- **Duplicate events.** A DynamoDB conditional write binds a job to one S3 version. A time-limited claim lets another worker recover an interrupted job while preventing stale writes.
- **Retries.** SQS retries transient failures. A separate Lambda consumes the dead-letter queue and records the failure so the user can see the final status.
- **Validation.** Pydantic checks the response schema. Missing fields stay null. For USD invoices, CloudDoc compares line amounts, subtotals and totals with a one-cent tolerance.

## Run locally

Clone the repository and use Python 3.12. The offline demo runs without AWS credentials.

```sh
git clone https://github.com/LeyuLeyuWang/CloudDoc.git
cd CloudDoc
```

Create and activate a virtual environment.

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

With `CLOUDDOC_API_URL` unset, select **sample-06.pdf** and click **Process fixture**. The invoice includes a $5 discount. CloudDoc flags the difference and preserves the printed total for review. Offline mode uses Moto to simulate AWS services and supplies the labeled answer in place of inference. The Streamlit session retains completed jobs and exports.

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

Run `python -m scripts.smoke_test` and `python -m scripts.cleanup` for offline dry runs. See the [evaluation report](docs/evaluation.md) for scoring rules, measured results and remaining live checks.
