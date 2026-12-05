"""Lambda: log every photo uploaded to the Maintenix S3 bucket into DynamoDB.

Trigger: S3 "ObjectCreated" events on the photo bucket.
Environment variable: TABLE_NAME (default "maintenix-audit").
Writes items in the same table the Django app uses for its audit trail:
    entity = "PHOTO#<object key>", event_ts = "<UTC timestamp>#<id>"
"""
import os
import uuid
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("TABLE_NAME", "maintenix-audit"))


def build_item(record):
    """Turn one S3 event record into a DynamoDB item."""
    s3 = record["s3"]
    key = unquote_plus(s3["object"]["key"])  # S3 URL-encodes keys in events
    ext = key.rsplit(".", 1)[-1].lower() if "." in key else ""
    now = datetime.now(timezone.utc).isoformat()
    return {
        "entity": f"PHOTO#{key}",
        "event_ts": f"{now}#{uuid.uuid4().hex[:8]}",
        "event_type": "photo_uploaded",
        "actor": "s3-event",
        "bucket": s3["bucket"]["name"],
        "size_bytes": int(s3["object"].get("size", 0)),
        "photo_kind": key.split("/", 1)[0] if "/" in key else "unknown",
        "valid_image_type": ext in ALLOWED_EXTENSIONS,
    }


def lambda_handler(event, context):
    table = _table()
    count = 0
    for record in event.get("Records", []):
        if not record.get("eventName", "").startswith("ObjectCreated"):
            continue
        table.put_item(Item=build_item(record))
        count += 1
    return {"logged": count}
