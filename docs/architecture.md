# Architecture and failure handling

The API Lambda validates metadata and conditionally creates a UUID-keyed row before signing a five-minute S3 POST. Boto3 adds the exact object key and bucket conditions. The application supplies the content type in both the form and policy, and requires the declared byte count. The original filename is display metadata. The signing role can write only to the upload prefix. API routes require SigV4 with the execute-api service. [Presigned POST parameters](https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/generate_presigned_post.html) · [HTTP API IAM authorization](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-access-control-iam.html)

The bucket publishes ObjectCreated events to a same-region standard queue. S3 sends URL-encoded keys and a version ID for versioned objects. The parser validates the source, bucket, key shape, UUID and version. Test notifications are acknowledged. Malformed notifications retry and unknown jobs are acknowledged. Each nested record is handled independently so malformed siblings cannot prevent valid jobs from finishing. [S3 notification structure](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-content-structure.html)

| State | Event | Result |
|---|---|---|
| WAITING_UPLOAD | Unclaimed after five minutes | GET displays UPLOAD_EXPIRED. Delayed notifications remain eligible. |
| WAITING_UPLOAD / RETRY_PENDING | Matching object | Conditional update binds the first accepted version, issues a random token, increments attempts and leases for 150 seconds. |
| PROCESSING | Same version, active lease | Return the message ID for retry. |
| PROCESSING | Same version, expired lease | New worker claims ownership. Its token fences the previous worker. |
| PROCESSING | Valid result | Save COMPLETED, metrics and review warnings in one conditional write. |
| PROCESSING | Invalid file/output or configuration failure | Save FAILED and a safe error code. |
| PROCESSING | Transient dependency failure | Release lease into RETRY_PENDING and return batch failure. |
| Eligible job | DLQ delivery | Wait for any active lease, then conditionally save RETRY_EXHAUSTED. An unbound waiting job can be finalized if earlier claims all failed. |
| Terminal job or different version | Duplicate notification | Acknowledge without model invocation. |

The source visibility timeout is 720 seconds for a 120-second worker. The worker and event mapping both cap concurrency at two. Each batch contains one SQS message. The mapping accepts partial failure responses. Three unsuccessful receives lead to redrive. The finalizer consumes its queue and persists a safe failure summary. A failed conditional completion cannot overwrite a newer claim. State-write failures preserve the message for retry. [Lambda SQS configuration](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html) · [Partial batch handling](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html) · [SAM mapping options](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-property-function-sqs.html)

The worker fetches the bound version and checks length, format and page or pixel limits before inference. A PDF is sent in a document block with a neutral name. Images use png or jpeg image blocks. Both include the extraction instruction and raw bytes. The worker checks the stop reason and validates a single JSON object. No tools or follow-up model calls are configured. A model can still extract incorrect values. A null field is an explicit unknown; omission of a required key is invalid output. Parsing and business review are independent. USD arithmetic uses Decimal with a one-cent tolerance. Other currencies receive a warning. [Nova document inputs](https://docs.aws.amazon.com/nova/latest/userguide/modalities-document-examples.html) · [Boto3 Converse](https://docs.aws.amazon.com/boto3/latest/reference/services/bedrock-runtime/client/converse.html)

The API has PutItem/GetItem and upload signing permissions. The worker has GetItem/UpdateItem, version-specific reads, source queue consumption and InvokeModel on the configured ARNs. The finalizer can consume the DLQ and read/update jobs. Each execution role writes to its own seven-day log group. Document text, upload policies, model output and stack traces are excluded from application log fields. The UI renders extracted data as JSON and quotes potentially executable CSV text.
