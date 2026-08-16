"""Async hard-delete worker (FR-11).

Drains the delete queue, removes every S3 version of the object and then the DynamoDB
record. Runs as a separate ECS service so API latency never depends on S3 cleanup.
"""

import json
import logging
import signal
import sys
from types import FrameType

from app.aws import sqs_client
from app.config import get_settings
from app.repository import FileRepository
from app.storage import ObjectStore

logger = logging.getLogger(__name__)
_running = True


def _stop(_signum: int, _frame: FrameType | None) -> None:
    global _running
    _running = False


def process_message(body: str, repository: FileRepository, store: ObjectStore) -> None:
    payload = json.loads(body)
    file_id = payload["fileId"]
    record = repository.get(file_id)
    if record is not None and record.status != "DELETED":
        logger.warning("Skipping %s: record is no longer marked DELETED", file_id)
        return

    versions = store.delete_all_versions(payload["s3Key"])
    repository.hard_delete(file_id)
    logger.info("Hard-deleted %s (%d S3 versions removed)", file_id, versions)


def run() -> None:
    settings = get_settings()
    if not settings.delete_queue_url:
        logger.error("DELETE_QUEUE_URL is not configured")
        sys.exit(1)

    repository = FileRepository()
    store = ObjectStore()
    client = sqs_client()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    while _running:
        response = client.receive_message(
            QueueUrl=settings.delete_queue_url,
            MaxNumberOfMessages=10,
            WaitTimeSeconds=20,
        )
        for message in response.get("Messages", []):
            try:
                process_message(message["Body"], repository, store)
            except Exception:  # noqa: BLE001 - keep draining; SQS redrive handles retries
                logger.exception("Failed to process delete message")
                continue
            client.delete_message(
                QueueUrl=settings.delete_queue_url, ReceiptHandle=message["ReceiptHandle"]
            )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
