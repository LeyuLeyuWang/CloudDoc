"""Delete only a verified CloudDoc development stack. The default prints a plan offline."""

import argparse
import json
import re
import subprocess
import time

import boto3


def wait_disabled(lamb, uuid):
    for _ in range(90):
        state = lamb.get_event_source_mapping(UUID=uuid)["State"]
        if state == "Disabled":
            return
        if state == "Enabled":
            lamb.update_event_source_mapping(UUID=uuid, Enabled=False)
        time.sleep(2)
    raise RuntimeError("Mapping did not stop. Re-run cleanup after checking Lambda.")


def empty_bucket(s3, bucket, account):
    # Start each page at the beginning because deletion changes pagination markers.
    while True:
        page = s3.list_object_versions(Bucket=bucket, ExpectedBucketOwner=account, MaxKeys=1000)
        objects = [
            {"Key": obj["Key"], "VersionId": obj["VersionId"]}
            for kind in ("Versions", "DeleteMarkers")
            for obj in page.get(kind, [])
        ]
        if not objects:
            return
        result = s3.delete_objects(
            Bucket=bucket, ExpectedBucketOwner=account, Delete={"Objects": objects}
        )
        if result.get("Errors"):
            raise RuntimeError("S3 could not remove every version. Inspect bucket permissions.")


def cleanup(args):
    if not re.fullmatch(r"clouddoc-[a-z0-9-]*dev", args.stack):
        raise ValueError("Expected a clouddoc- development stack ending in dev")
    if args.confirm is None:
        print(
            f"Dry run for {args.stack}: pause uploads and mappings, empty the stack bucket, delete stack."
        )
        return
    if args.confirm != args.stack:
        raise ValueError("Confirmation must equal the exact development stack name.")
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    cf = session.client("cloudformation")
    stack = cf.describe_stacks(StackName=args.stack)["Stacks"][0]
    if stack.get("Description") != "CloudDoc personal invoice processor":
        raise ValueError("Unexpected stack description")
    resources = {
        r["LogicalResourceId"]: r
        for page in cf.get_paginator("list_stack_resources").paginate(StackName=stack["StackId"])
        for r in page["StackResourceSummaries"]
    }

    def physical(name, kind):
        resource = resources[name]
        if resource["ResourceType"] != kind:
            raise ValueError(f"Unexpected type for {name}")
        return resource["PhysicalResourceId"]

    bucket = physical("UploadBucket", "AWS::S3::Bucket")
    params = {p["ParameterKey"]: p["ParameterValue"] for p in stack["Parameters"]}
    if bucket != params["UploadBucketName"] or params["StageName"] != "dev":
        raise ValueError("Development stage and bucket parameters must match.")
    account = session.client("sts").get_caller_identity()["Account"]
    s3 = session.client("s3")
    lamb = session.client("lambda")
    policy = json.loads(s3.get_bucket_policy(Bucket=bucket, ExpectedBucketOwner=account)["Policy"])
    if not any(s.get("Sid") == "PauseCloudDocUploads" for s in policy["Statement"]):
        partition = stack["StackId"].split(":")[1]
        policy["Statement"].append(
            {
                "Sid": "PauseCloudDocUploads",
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:PutObject",
                "Resource": f"arn:{partition}:s3:::{bucket}/*",
            }
        )
        s3.put_bucket_policy(Bucket=bucket, ExpectedBucketOwner=account, Policy=json.dumps(policy))
    lamb.put_function_concurrency(
        FunctionName=physical("ApiFunction", "AWS::Lambda::Function"),
        ReservedConcurrentExecutions=0,
    )
    for name in ("WorkerFunctionMessages", "FinalizerFunctionMessages"):
        wait_disabled(lamb, physical(name, "AWS::Lambda::EventSourceMapping"))
    empty_bucket(s3, bucket, account)
    subprocess.run(
        [
            "sam",
            "delete",
            "--no-prompts",
            "--stack-name",
            args.stack,
            "--profile",
            args.profile,
            "--region",
            args.region,
        ],
        check=True,
    )
    cf.get_waiter("stack_delete_complete").wait(StackName=stack["StackId"])
    logs = session.client("logs")
    residual = [
        g["logGroupName"]
        for p in logs.get_paginator("describe_log_groups").paginate(
            logGroupNamePrefix=f"/aws/lambda/{args.stack}-"
        )
        for g in p["logGroups"]
    ]
    print("Stack deleted. Remaining matching log groups:", residual)
    print("Inspect shared SAM artifacts and billing separately.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stack", default="clouddoc-dev")
    parser.add_argument("--profile", default="clouddoc-dev")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--confirm", metavar="EXACT_STACK_NAME")
    cleanup(parser.parse_args())
