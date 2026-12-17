# Development stack runbook

## Live Ohio deployment, 2026-12-16

Use profile `clouddoc-dev`, region `us-east-2` and stack **`clouddoc-v1-dev`** for this deployment. Substitute that stack name in the examples below. Retrieve the API URL from the stack's ApiUrl output. The worker is `clouddoc-v1-dev-worker`.

The deployment used SAM's local translator and submitted the expanded template directly to CloudFormation with the dedicated role `CloudDocDevStackExecution`. The packaged template and execution policy are in the local ignored `.aws-sam` directory. The role is scoped to the deployed API and queue mapping IDs. Review those permissions before replacing either resource.

For an offline preview use `python -m scripts.cleanup --stack clouddoc-v1-dev --region us-east-2`. The deployment artifact bucket and execution role were created outside the stack. Find the bucket in the packaged template under the API function's code location. After confirmed stack deletion, separately check those resources for remaining artifacts and dependencies before removing them.

## Before deployment

1. Use a dedicated development account or role and short stack name `clouddoc-dev`. Configure AWS CLI v2 SSO, then verify `aws sts get-caller-identity --profile clouddoc-dev` and select the same region for the stack, SDK and UI. Keep credentials and signed form fields out of source control.
2. Review Bedrock on-demand prices, S3, SQS, Lambda, API Gateway, DynamoDB, log ingestion, custom metrics and alarms. Configure AWS Budgets notifications at $1, $5 and $10 or your chosen thresholds. Inspect Billing → Budgets and Cost Explorer. These notifications can be delayed. No stack resources implement a hard spending cap. [Bedrock prices](https://aws.amazon.com/bedrock/pricing/) · [AWS Free Tier](https://aws.amazon.com/free/)
3. In the Bedrock console, verify access to a low-cost model with Converse, PDF document and PNG/JPEG image inputs in the selected region. Use `aws bedrock list-foundation-models --region us-east-1 --profile clouddoc-dev` for the catalog. For a profile use `aws bedrock get-inference-profile --inference-profile-identifier <id> --region us-east-1 --profile clouddoc-dev`. Inspect the returned profile and destination model ARNs. Review data residency, service control policies and IAM in every destination. Supply the approved model ID and exact resource ARNs to SAM. Account access and input compatibility require the authorized smoke test. [Cross-region prerequisites](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-prereq.html)
4. Choose a unique lowercase S3 bucket name. Check the Lambda regional concurrency quota allows two reservations of two and leaves the required unreserved pool. Use SAM validation and the Linux container build commands in the README. Inspect the change set with `sam deploy --guided` before confirming. The optional SNS email requires subscription confirmation. Otherwise inspect alarms in CloudWatch.
5. Grant the trusted UI profile an identity policy with `execute-api:Invoke` on the two route ARNs below, substituting the API ID, account, partition, region and stage. The caller needs no direct S3 or DynamoDB grants. The role that deploys the stack needs separate CloudFormation, SAM artifact and resource management permissions.

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "execute-api:Invoke",
    "Resource": [
      "arn:aws:execute-api:us-east-1:ACCOUNT:API_ID/dev/POST/jobs",
      "arn:aws:execute-api:us-east-1:ACCOUNT:API_ID/dev/GET/jobs/*"
    ]
  }]
}
```

## Smoke tests after explicit approval

Set the profile, region and API URL from stack outputs as described in the README. Run the dry run first. Each live command defaults to one document. Polling stops after two minutes. A later response is available via GET in the UI. Saved results include the job ID, processing attempts, model metrics and observed elapsed time. The invalid case saves under a separate directory.

```sh
python -m scripts.smoke_test
python -m scripts.smoke_test --live --case pdf
python -m scripts.smoke_test --live --case image
python -m scripts.smoke_test --live --case invalid
python -m scripts.evaluate measurements
```

Confirm the PDF and image complete and the damaged PDF fails with INVALID_FILE without a model completion. Use the job ID to correlate API and worker logs. The API throttle may return HTTP 429. Wait briefly and refresh. For HTTP 403 check the session expiry, region, stage and route grants. For DEPENDENCY_CONFIGURATION check the model/profile ID, InvokeModel permissions, destination regions and bound object availability. A validation warning can legitimately flag a discount, shipping or missing field.

**Duplicate delivery drill.** Use only an approved dev stack and an already COMPLETED job. Read its exact bucket, key and object_version_id with a DynamoDB GetItem from the operator profile. In the SQS console send the following body to the stack's processing queue using those exact values. Then compare the job result, attempts and updated_at with the saved response. Expect an ignored notification in the worker log and unchanged stored values.

```json
{"Records":[{"eventSource":"aws:s3","eventName":"ObjectCreated:Post","s3":{"bucket":{"name":"BUCKET"},"object":{"key":"uploads/JOB_UUID/source.pdf","versionId":"BOUND_VERSION"}}}]}
```

**Fault handling.** Run `pytest tests/integration/test_pipeline.py -q` locally to exercise throttling, expired leases, stale writes and DLQ finalization. To check deployed caller IAM, query the same route from an explicitly approved dev profile with no invoke permission and verify denial. A live failure drill can use an isolated development queue and synthetic event with separately approved permissions. Avoid generating paid calls to force retry exhaustion.

## Pause and investigate

Use the Lambda console → worker → event source mapping → Disable, or get its UUID with `aws lambda list-event-source-mappings --function-name clouddoc-dev-worker --profile clouddoc-dev`, then run `aws lambda update-event-source-mapping --uuid <uuid> --no-enabled --profile clouddoc-dev`. Let in-flight workers finish. A paused queue retains messages for four days. Resume with `--enabled` after investigation.

To stop new submissions, revoke the caller's route grants or set API Lambda reserved concurrency to zero. To block already issued upload forms, add an explicit deny for s3:PutObject on the bucket's uploads prefix to the bucket policy. Preserve the existing TLS denial. Remove the temporary deny and restore concurrency to two when resuming. Check for CloudFormation drift.

Inspect worker/finalizer errors, source message age, DLQ depth and retry-exhausted metric. The finalizer consumes messages quickly, so a visible-message alarm may miss them. Its per-record retry log metric also alerts when a partial failure returns HTTP success to Lambda. Logs expire after seven days. DynamoDB TTL deletion and S3 lifecycle processing are asynchronous. Noncurrent versions expire seven days after becoming noncurrent.

## Cleanup after explicit confirmation

```sh
python -m scripts.cleanup --stack clouddoc-dev
python -m scripts.cleanup --stack clouddoc-dev --profile clouddoc-dev --region us-east-1 --confirm clouddoc-dev
```

The first command is offline. The confirmed command checks the stack description, resource types, development stage, bucket parameter and account ownership. It denies new uploads, sets API concurrency to zero, stops both queue mappings, removes object versions and delete markers in batches, invokes SAM delete and waits for CloudFormation. If interrupted before deletion, inspect the paused resources and re-run against that same stack. Review remaining stack events for DELETE_FAILED resources. Inspect matching log groups, shared SAM artifact storage and subsequent billing. Leave shared buckets and other stacks' objects intact.
