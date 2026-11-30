import logging

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings
from app.schemas import RunOut

logger = logging.getLogger(__name__)

# Fail fast: without these, an unreachable AWS endpoint can hang a request
# for a minute or more while boto3 retries.
aws_config = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 1})


def aws_client(service: str):
    return boto3.client(
        service,
        endpoint_url=settings.aws_endpoint_url,
        region_name=settings.aws_region,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
        config=aws_config,
    )


def upload_run_report(run: dict) -> None:
    if settings.reports_bucket is None:
        return
    key = f"reports/{run['job_id']}/{run['id']}.json"
    try:
        aws_client("s3").put_object(
            Bucket=settings.reports_bucket,
            Key=key,
            Body=RunOut.model_validate(run).model_dump_json().encode(),
            ContentType="application/json",
        )
    except (BotoCoreError, ClientError):
        logger.exception("Could not upload report for run %s", run["id"])


def send_failure_alert(run: dict) -> None:
    if settings.alerts_queue_name is None or run["status"] != "failed":
        return
    try:
        sqs = aws_client("sqs")
        queue_url = sqs.get_queue_url(QueueName=settings.alerts_queue_name)["QueueUrl"]
        sqs.send_message(
            QueueUrl=queue_url,
            MessageBody=RunOut.model_validate(run).model_dump_json(),
        )
    except (BotoCoreError, ClientError):
        logger.exception("Could not send failure alert for run %s", run["id"])
