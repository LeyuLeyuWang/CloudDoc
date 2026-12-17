# Evaluation and demonstration report

## Reproduce offline checks

The ten labeled synthetic invoices include text PDFs, PNGs and lightly rotated JPEGs. Fixtures vary layout, tax, fractional quantity, currency, missing fields and discounts. Sample 10 has two line items. Labels come from explicit case definitions independent of model output. Regenerate with `python -m scripts.generate_fixtures`.

Run `python -m scripts.evaluate measurements` from the repository root. Each prediction must have the same stem as its expected JSON, such as `sample-01.json`. Supply a saved GET response or exported invoice. Rename a UI export to the fixture stem. A missing directory represents zero submitted predictions. Use `python -m scripts.evaluate fixtures/expected` as a scorer identity check only.

| Metric | Numerator and denominator |
|---|---|
| Header field accuracy | Correct non-null expected header values / all non-null expected header values across all labeled cases. |
| Document exact match | All header fields including expected nulls and all ordered line items match / all cases. |
| Line item exact match | Complete ordered list with every field equal / all cases. |
| JSON/schema valid rate | Parseable invoice conforming to the runtime schema and size limit / all cases. |
| Completion rate | Saved COMPLETED job envelopes or valid standalone exports / all cases. |
| Review rate | Review flags / valid completed predictions. For plain exports, recompute the same business checks. |

Numeric strings compare as Decimal. Dates must already be unambiguous ISO dates. Trim text, fold vendor case and collapse vendor whitespace. Other text and currency codes compare exactly. Missing, malformed and failed predictions contribute zero matches while remaining in the dataset denominator. Valid responses containing a null at a non-null expected field lose that field's credit. An unexpected value at an expected-null field prevents document exact match. A zero denominator is reported as a null rate.

## Live demonstration record

| Check | Result |
|---|---|
| Region and model | us-east-2, direct regional model `arn:aws:bedrock:us-east-2::foundation-model/amazon.nova-lite-v1:0` |
| Deployment and access | CloudFormation UPDATE_COMPLETE using the locally expanded SAM template. Signed create and read succeeded. Unsigned GET returned HTTP 403. |
| PDF extraction | On 2026-12-16 UTC, sample-01.pdf matched all seven header fields and the full line item. No review flags. Image and browser exports NOT RUN in AWS. |
| Invalid document rejected before inference | NOT RUN in AWS |
| Duplicate delivered after completion and terminal result preserved | NOT RUN in AWS |
| CloudWatch evidence and cleanup | Worker logged completion on attempt 1 in 2,395 ms. Development stack retained. Failed deployment stacks deleted. |
| Single observation | 8.578 seconds including upload and polling, 2,259 ms model latency, 1,905 input and 119 output tokens. Zero worker retries. Billed cost unverified. |

Run command was `python -m scripts.smoke_test --live --case pdf --count 1`. The first upload received HTTP 307 before processing. After switching to regional S3 POST URLs, a fresh job completed. The saved API response is in `measurements/sample-01.json`. DynamoDB confirmed the bound object version and matching result.

After approval record the commit, UTC date, region, actual model/profile, fixture names, command line and CloudWatch observations here. Keep redacted raw GET responses in the ignored measurements directory. The smoke tool records elapsed_seconds (upload, queueing, inference and polling), metrics.latency_ms (Bedrock), input/output token counts and attempts. Report retries per job as attempts minus one for jobs claimed at least once. Annotate failures, polling timeouts and sample size. A two-minute polling limit can censor wall-clock latency. A job's stored metrics describe its successful inference only. Duplicate inference after a crash can increase billed usage. Compare billing to observed tokens before reporting costs. Ten examples support a demonstration, not a general accuracy or throughput claim.
