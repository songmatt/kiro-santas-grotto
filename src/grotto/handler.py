import base64
import json
import os
import time
import uuid
from datetime import datetime, timezone

from .logging_safe import logger
from .orders import Allowed, Deps, Failed, Refused, place_order
from .receipts import to_public_receipt

MAX_BODY = 10 * 1024
_deps = None


def _get_deps():
    global _deps
    if _deps is None:
        import boto3
        from .mock_registry import MockRegistry
        from .receipts import DynamoReceiptStore
        if os.environ.get("REGISTRY_URL"):
            raise RuntimeError("HTTP Registry client not wired yet")  # task 9
        table = boto3.resource("dynamodb").Table(os.environ["RECEIPTS_TABLE"])
        _deps = Deps(
            registry=MockRegistry(),
            store=DynamoReceiptStore(table),
            now=lambda: datetime.now(timezone.utc).replace(microsecond=0),
            new_id=lambda: f"{int(time.time() * 1000):013d}-{uuid.uuid4().hex[:12]}",
        )
    return _deps


def _response(status, payload):
    return {"statusCode": status, "headers": {"content-type": "application/json"},
            "body": json.dumps(payload)}


def _parse_body(event):
    raw = event.get("body") or ""
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        if len(raw.encode("utf-8")) > MAX_BODY:
            return None
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None


_FAILED_STATUS = {"bad_input": 400, "unknown_citizen": 404, "registry_unavailable": 503,
                  "registry_error": 502, "internal_error": 500}


def to_http(outcome):
    if isinstance(outcome, Allowed):
        return 200, {"status": "allowed", "receipt": outcome.receipt}
    if isinstance(outcome, Refused):
        return 200, {"status": "refused", "reason": outcome.reason}
    assert isinstance(outcome, Failed)
    return _FAILED_STATUS.get(outcome.reason, 500), {"status": "error", "reason": outcome.reason}


def lambda_handler(event, context):
    try:
        route = event.get("routeKey", "")
        sub = event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]
        if not isinstance(sub, str) or not sub:
            raise KeyError
    except (KeyError, TypeError, AttributeError):
        return _response(401, {"message": "Unauthorized"})
    try:
        deps = _get_deps()
        if route == "POST /api/orders":
            status, payload = to_http(place_order(_parse_body(event), sub, deps))
            return _response(status, payload)
        if route == "GET /api/orders":
            return _response(200, {"receipts": [to_public_receipt(r) for r in deps.store.list_for(sub)]})
        return _response(404, {"status": "error", "reason": "bad_input"})
    except Exception as exc:  # log the class name only
        logger.error({"event": "unhandled_error", "error": type(exc).__name__})
        return _response(500, {"status": "error", "reason": "internal_error"})
