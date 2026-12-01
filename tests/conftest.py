import itertools
import json
from datetime import datetime, timezone

import pytest

from grotto import handler, logging_safe
from grotto.mock_registry import MockRegistry
from grotto.orders import Deps
from grotto.receipts import InMemoryReceiptStore

FIXED_NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def store():
    return InMemoryReceiptStore()


@pytest.fixture
def make_deps(store):
    def _make(registry=None, store_=None):
        counter = itertools.count()
        return Deps(
            registry=registry or MockRegistry(),
            store=store_ or store,
            now=lambda: FIXED_NOW,
            new_id=lambda: f"id-{next(counter):03d}",
        )
    return _make


@pytest.fixture
def deps(make_deps):
    return make_deps()


@pytest.fixture
def logs():
    """Captures every log line the app writes."""
    lines = []
    original = logging_safe.logger.sink
    logging_safe.logger.sink = lines.append
    yield lines
    logging_safe.logger.sink = original


@pytest.fixture
def lambda_deps(deps, monkeypatch):
    """Installs test deps in the handler so no AWS is touched."""
    monkeypatch.setattr(handler, "_deps", deps)
    return deps


def api_event(route, sub="user-1", body=None, raw_body=None, base64=False, claims=None):
    event = {"routeKey": route}
    if raw_body is not None:
        event["body"] = raw_body
    elif body is not None:
        event["body"] = json.dumps(body)
    if base64:
        event["isBase64Encoded"] = True
    if claims is not None:
        event["requestContext"] = {"authorizer": {"jwt": {"claims": claims}}}
    elif sub is not None:
        event["requestContext"] = {"authorizer": {"jwt": {"claims": {"sub": sub}}}}
    return event


def order_body(shop="santas-grotto", registry_id="NP-000123", quantity=2, **extra):
    return {"shop": shop, "registry_id": registry_id, "quantity": quantity, **extra}
