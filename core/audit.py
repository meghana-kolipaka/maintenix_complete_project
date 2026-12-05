"""Audit trail for maintenance requests.

Events (request created, technician assigned, status changed) are written to a
DynamoDB table when ``AUDIT_BACKEND=dynamodb``. With the default backend
(``none``) nothing happens, so local development and tests need no AWS access.

Table design (single table, shared with the upload-logger Lambda):
    partition key  entity    e.g. "REQUEST#12" or "PHOTO#problem_photos/a.jpg"
    sort key       event_ts  ISO-8601 UTC timestamp + short id (keeps keys unique)
"""
import logging
import uuid
from datetime import datetime, timezone

from django.conf import settings

logger = logging.getLogger(__name__)


def _table():
    import boto3  # imported lazily so the app starts without AWS configured

    dynamodb = boto3.resource("dynamodb", region_name=settings.AWS_REGION)
    return dynamodb.Table(settings.AUDIT_TABLE_NAME)


def record_event(request_obj, event_type, actor=None, from_status="", to_status="", details=""):
    """Write one audit event. Never raises: an audit failure must not break a request."""
    if settings.AUDIT_BACKEND != "dynamodb":
        return False
    now = datetime.now(timezone.utc).isoformat()
    item = {
        "entity": f"REQUEST#{request_obj.pk}",
        "event_ts": f"{now}#{uuid.uuid4().hex[:8]}",
        "event_type": event_type,
        "actor": getattr(actor, "username", "") or "system",
        "request_title": request_obj.title,
    }
    if from_status or to_status:
        item["from_status"] = from_status
        item["to_status"] = to_status
    if details:
        item["details"] = details
    try:
        _table().put_item(Item=item)
        return True
    except Exception:  # noqa: BLE001 - deliberately broad, see docstring
        logger.exception("Could not write audit event %s for request %s", event_type, request_obj.pk)
        return False
