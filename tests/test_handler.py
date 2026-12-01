import base64
import json

import pytest

from grotto import handler
from grotto.receipts import StoreError
from conftest import api_event, order_body

POST, GET = "POST /api/orders", "GET /api/orders"


def call(event):
    resp = handler.lambda_handler(event, None)
    return resp["statusCode"], json.loads(resp["body"]), resp


# ---- authentication / sub --------------------------------------------------

@pytest.mark.parametrize("event", [
    api_event(POST, sub=None, body=order_body()),                       # no requestContext
    api_event(POST, claims={}, body=order_body()),                      # no sub claim
    api_event(POST, claims={"sub": ""}, body=order_body()),
    api_event(POST, claims={"sub": None}, body=order_body()),
    api_event(POST, claims={"sub": 123}, body=order_body()),
    api_event(GET, sub=None),
    {"routeKey": POST, "requestContext": {}},
    {"routeKey": POST, "requestContext": {"authorizer": None}},
    {"routeKey": POST, "requestContext": {"authorizer": {"jwt": None}}},
    {"routeKey": POST, "requestContext": {"authorizer": {"jwt": {"claims": None}}}},
    {},
])
def test_missing_or_invalid_sub_is_401_and_nothing_stored(lambda_deps, store, event):
    status, body, _ = call(event)
    assert status == 401
    assert body == {"message": "Unauthorized"}
    assert store.items == []


def test_purchaser_is_the_token_sub(lambda_deps, store):
    call(api_event(POST, sub="sub-abc", body=order_body(purchaser="someone-else")))
    assert [r["purchaser"] for r in store.items] == ["sub-abc"]


# ---- POST ------------------------------------------------------------------

def test_post_allowed(lambda_deps, store):
    status, body, resp = call(api_event(POST, body=order_body()))
    assert status == 200
    assert body["status"] == "allowed"
    assert body["receipt"]["total"] == "24.00"
    assert resp["headers"]["content-type"] == "application/json"
    assert "NP-000123" not in resp["body"]
    assert "purchaser" not in body["receipt"]


def test_post_refused_is_200_and_stores_nothing(lambda_deps, store):
    status, body, _ = call(api_event(POST, body=order_body(registry_id="NP-000002")))
    assert (status, body) == (200, {"status": "refused", "reason": "not_eligible"})
    assert store.items == []


@pytest.mark.parametrize("rid,status,reason", [
    ("NP-000404", 404, "unknown_citizen"),
    ("NP-000503", 503, "registry_unavailable"),
    ("NP-000999", 502, "registry_error"),
])
def test_post_error_status_mapping(lambda_deps, store, rid, status, reason):
    got, body, resp = call(api_event(POST, body=order_body(registry_id=rid)))
    assert got == status
    assert body == {"status": "error", "reason": reason}
    assert rid not in resp["body"]
    assert store.items == []


@pytest.mark.parametrize("kwargs", [
    {"raw_body": "{not json"},
    {"raw_body": ""},
    {"raw_body": "null"},
    {"raw_body": "[]"},
    {"raw_body": '"text"'},
    {"raw_body": "\xff\xfe"},
    {},                                                    # no body at all
    {"raw_body": "!!!notbase64!!!", "base64": True},
    {"raw_body": base64.b64encode(b"\xff\xfe\xfd").decode(), "base64": True},   # invalid utf-8
    {"raw_body": base64.b64encode(b"{bad").decode(), "base64": True},
])
def test_unparseable_bodies_are_400(lambda_deps, store, kwargs):
    status, body, _ = call(api_event(POST, **kwargs))
    assert (status, body) == (400, {"status": "error", "reason": "bad_input"})
    assert store.items == []


def test_base64_body_is_decoded(lambda_deps, store):
    encoded = base64.b64encode(json.dumps(order_body()).encode()).decode()
    status, body, _ = call(api_event(POST, raw_body=encoded, base64=True))
    assert status == 200 and body["status"] == "allowed"


def test_body_over_10kb_is_rejected_even_if_valid_json(lambda_deps, store):
    big = json.dumps(order_body(padding="x" * 11_000))
    status, body, _ = call(api_event(POST, raw_body=big))
    assert (status, body["reason"]) == (400, "bad_input")
    assert store.items == []


def test_body_just_under_limit_is_accepted(lambda_deps):
    body = order_body()
    body["padding"] = "x" * (10 * 1024 - len(json.dumps(body)) - 20)
    status, out, _ = call(api_event(POST, raw_body=json.dumps(body)))
    assert status == 200 and out["status"] == "allowed"


# ---- GET -------------------------------------------------------------------

def test_get_empty(lambda_deps):
    assert call(api_event(GET))[:2] == (200, {"receipts": []})


def test_get_returns_only_callers_receipts_without_purchaser(lambda_deps):
    call(api_event(POST, sub="alice", body=order_body()))
    call(api_event(POST, sub="alice", body=order_body(shop="mulled-wine-stall", quantity=3)))
    call(api_event(POST, sub="bob", body=order_body(quantity=1)))
    _, alice, _ = call(api_event(GET, sub="alice"))
    _, bob, _ = call(api_event(GET, sub="bob"))
    _, carol, _ = call(api_event(GET, sub="carol"))
    assert len(alice["receipts"]) == 2 and len(bob["receipts"]) == 1 and carol["receipts"] == []
    assert all("purchaser" not in r for r in alice["receipts"] + bob["receipts"])
    assert "alice" not in json.dumps(bob) and "bob" not in json.dumps(alice)


def test_get_never_leaks_registry_id(lambda_deps):
    call(api_event(POST, body=order_body(registry_id="NP-000321")))
    _, _, resp = call(api_event(GET))
    assert "NP-000321" not in resp["body"]


def test_refused_order_does_not_appear_in_get(lambda_deps):
    call(api_event(POST, body=order_body(registry_id="NP-000002")))
    assert call(api_event(GET))[1] == {"receipts": []}


# ---- routing ---------------------------------------------------------------

@pytest.mark.parametrize("route", ["DELETE /api/orders", "GET /api/other", "PUT /api/orders", "", "POST /api/orders/1"])
def test_unknown_routes_are_404(lambda_deps, route):
    status, body, _ = call(api_event(route))
    assert status == 404


# ---- error handling --------------------------------------------------------

def test_store_failure_on_post_is_500_internal_error(lambda_deps, monkeypatch, store):
    def boom(receipt):
        raise StoreError()
    monkeypatch.setattr(store, "put", boom)
    status, body, _ = call(api_event(POST, body=order_body()))
    assert (status, body) == (500, {"status": "error", "reason": "internal_error"})


def test_store_failure_on_get_is_500(lambda_deps, monkeypatch, store):
    monkeypatch.setattr(store, "list_for", lambda sub: (_ for _ in ()).throw(StoreError()))
    status, body, _ = call(api_event(GET))
    assert (status, body) == (500, {"status": "error", "reason": "internal_error"})


def test_unexpected_exception_logs_only_class_name_and_hides_secret(lambda_deps, monkeypatch, logs):
    secret = "NP-000777 boom with citizen data"

    def boom(*a, **k):
        raise ValueError(secret)
    monkeypatch.setattr(lambda_deps.registry, "request_signal", boom)
    status, body, resp = call(api_event(POST, body=order_body(registry_id="NP-000777")))
    assert (status, body) == (500, {"status": "error", "reason": "internal_error"})
    assert "ValueError" in "".join(logs)
    assert "NP-000777" not in "".join(logs) and "boom" not in "".join(logs)
    assert "NP-000777" not in resp["body"]


def test_dependency_construction_failure_is_500_not_a_crash(monkeypatch):
    monkeypatch.setattr(handler, "_deps", None)
    monkeypatch.delenv("RECEIPTS_TABLE", raising=False)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    status, body, _ = call(api_event(POST, body=order_body()))
    assert (status, body) == (500, {"status": "error", "reason": "internal_error"})


def test_configured_registry_url_without_http_client_fails_closed(monkeypatch):
    monkeypatch.setattr(handler, "_deps", None)
    monkeypatch.setenv("REGISTRY_URL", "https://registry.example")
    monkeypatch.setenv("RECEIPTS_TABLE", "t")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    status, _, _ = call(api_event(POST, body=order_body()))
    assert status == 500   # never silently falls back to the mock


def test_handler_does_not_log_request_contents(lambda_deps, logs):
    call(api_event(POST, body=order_body(registry_id="NP-000555", note="secret-note")))
    joined = "".join(logs)
    assert "NP-000555" not in joined and "secret-note" not in joined


def test_to_http_unknown_failure_reason_defaults_to_500():
    from grotto.orders import Failed
    assert handler.to_http(Failed("something_new"))[0] == 500
