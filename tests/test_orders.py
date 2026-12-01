import pytest

from grotto.orders import Allowed, Failed, Refused, place_order
from grotto.receipts import StoreError
from grotto.registry import RegistryError, RegistryUnavailable, UnknownCitizen
from conftest import order_body


class FakeRegistry:
    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.calls = response, exc, []

    def request_signal(self, shop, registry_id):
        self.calls.append((shop.shop, registry_id))
        if self.exc:
            raise self.exc
        return self.response


class FailingStore:
    def put(self, receipt):
        raise StoreError()

    def list_for(self, purchaser):
        return []


def good(signal="on_nice_list", **over):
    return {"signal": signal, "result": True, "issued_at": "2026-12-01T12:00:00Z",
            "expires_at": "2026-12-01T13:00:00Z", **over}


# ---- happy paths -----------------------------------------------------------

@pytest.mark.parametrize("shop,qty,unit,total,item", [
    ("mulled-wine-stall", 1, "4.50", "4.50", "Mulled wine"),
    ("mulled-wine-stall", 6, "4.50", "27.00", "Mulled wine"),
    ("santas-grotto", 1, "12.00", "12.00", "Grotto visit"),
    ("santas-grotto", 4, "12.00", "48.00", "Grotto visit"),
])
def test_allowed_prices_come_from_server_config(deps, store, shop, qty, unit, total, item):
    outcome = place_order(order_body(shop=shop, quantity=qty), "sub-1", deps)
    assert isinstance(outcome, Allowed)
    assert outcome.receipt["unit_price"] == unit
    assert outcome.receipt["total"] == total
    assert outcome.receipt["item"] == item
    assert len(store.items) == 1
    assert store.items[0]["purchaser"] == "sub-1"


@pytest.mark.parametrize("shop,signal", [("mulled-wine-stall", "over_18"), ("santas-grotto", "on_nice_list")])
def test_each_shop_asks_for_its_own_signal(make_deps, shop, signal):
    seen = []

    class Spy(FakeRegistry):
        def request_signal(self, s, rid):
            seen.append(s.signal)
            return good(signal)

    place_order(order_body(shop=shop), "u", make_deps(registry=Spy()))
    assert seen == [signal]


def test_stored_receipt_has_exactly_the_allowed_fields(make_deps, store):
    reg = FakeRegistry(good(citizen_name="Rudolph", address="North Pole"))
    place_order(order_body(), "u", make_deps(registry=reg))
    assert set(store.items[0]) == {"purchaser", "order_id", "shop", "item", "quantity", "unit_price",
                                   "total", "created_at", "signal", "result", "issued_at", "expires_at"}
    assert "NP-000123" not in str(store.items)
    assert "Rudolph" not in str(store.items)


def test_public_receipt_omits_purchaser_and_evidence(deps):
    outcome = place_order(order_body(), "u", deps)
    assert set(outcome.receipt) == {"order_id", "shop", "item", "quantity", "unit_price", "total", "created_at"}


# ---- client-supplied values are ignored ------------------------------------

def test_client_price_and_purchaser_are_ignored(deps, store):
    body = order_body(price=0.01, unit_price="0.01", total="0.01", purchaser="attacker")
    outcome = place_order(body, "real-sub", deps)
    assert outcome.receipt["total"] == "24.00"
    assert store.items[0]["purchaser"] == "real-sub"


# ---- refused and registry errors store nothing -----------------------------

def test_refused_stores_nothing(deps, store):
    assert place_order(order_body(registry_id="NP-000002"), "u", deps) == Refused()
    assert store.items == []


@pytest.mark.parametrize("rid,reason", [
    ("NP-000404", "unknown_citizen"),
    ("NP-000503", "registry_unavailable"),
    ("NP-000999", "registry_error"),
])
def test_registry_failures_map_to_reasons_and_store_nothing(deps, store, rid, reason):
    assert place_order(order_body(registry_id=rid), "u", deps) == Failed(reason)
    assert store.items == []


@pytest.mark.parametrize("exc,reason", [
    (UnknownCitizen(), "unknown_citizen"),
    (RegistryUnavailable(), "registry_unavailable"),
    (RegistryError(), "registry_error"),
])
def test_registry_exceptions_do_not_escape(make_deps, store, exc, reason):
    outcome = place_order(order_body(), "u", make_deps(registry=FakeRegistry(exc=exc)))
    assert outcome == Failed(reason)
    assert store.items == []


@pytest.mark.parametrize("response", [
    None,
    "yes",
    [],
    {},
    good(signal="over_18"),                       # wrong signal for the Grotto
    good(signal=None),
    good(result="true"),                          # string, not bool
    good(result=1),                               # int, not bool
    good(result=None),
    {k: v for k, v in good().items() if k != "result"},
    {k: v for k, v in good().items() if k != "issued_at"},
    {k: v for k, v in good().items() if k != "expires_at"},
    good(issued_at=12345),
    good(expires_at=None),
])
def test_malformed_registry_answers_are_registry_error(make_deps, store, response):
    outcome = place_order(order_body(), "u", make_deps(registry=FakeRegistry(response)))
    assert outcome == Failed("registry_error")
    assert store.items == []


def test_receipt_write_failure_is_internal_error_never_allowed(make_deps):
    deps = make_deps(registry=FakeRegistry(good()), store_=FailingStore())
    assert place_order(order_body(), "u", deps) == Failed("internal_error")


# ---- bad input never reaches the registry ----------------------------------

@pytest.mark.parametrize("body", [
    None, "string", 42, [], [order_body()], {},
    order_body(shop="nope"), order_body(shop=None), order_body(shop=["santas-grotto"]),
    order_body(shop={"a": 1}), order_body(shop=""), order_body(shop="SANTAS-GROTTO"),
    order_body(registry_id=None), order_body(registry_id=123456), order_body(registry_id=""),
    order_body(registry_id="NP-12345"), order_body(registry_id="NP-1234567"),
    order_body(registry_id="np-123456"), order_body(registry_id="NP-12345a"),
    order_body(registry_id=" NP-123456"), order_body(registry_id="NP-123456\n"),
    order_body(registry_id="NP-123456 "), order_body(registry_id="NP-١٢٣٤٥٦"),
    order_body(quantity=0), order_body(quantity=-1), order_body(quantity=5),     # grotto max 4
    order_body(quantity=1.0), order_body(quantity=1.5), order_body(quantity="2"),
    order_body(quantity=True), order_body(quantity=False), order_body(quantity=None),
    order_body(quantity=[1]), order_body(quantity=10**30),
    order_body(shop="mulled-wine-stall", quantity=7),                            # stall max 6
    {"shop": "santas-grotto", "registry_id": "NP-000123"},                       # no quantity
    {"shop": "santas-grotto", "quantity": 1},                                    # no registry_id
    {"registry_id": "NP-000123", "quantity": 1},                                 # no shop
])
def test_bad_input_is_rejected_without_calling_registry(store, make_deps, body):
    reg = FakeRegistry(good())
    outcome = place_order(body, "u", make_deps(registry=reg))
    assert outcome == Failed("bad_input")
    assert reg.calls == []
    assert store.items == []


@pytest.mark.parametrize("shop,qty", [("mulled-wine-stall", 6), ("santas-grotto", 4), ("santas-grotto", 1)])
def test_quantity_boundaries_are_accepted(deps, shop, qty):
    assert isinstance(place_order(order_body(shop=shop, quantity=qty), "u", deps), Allowed)


# ---- logging ---------------------------------------------------------------

@pytest.mark.parametrize("rid", ["NP-000123", "NP-000002", "NP-000404", "NP-000503", "NP-000999"])
def test_registry_id_never_logged(deps, logs, rid):
    place_order(order_body(registry_id=rid), "u", deps)
    assert logs, "expected at least one log line for non-bad-input outcomes"
    assert all(rid not in line for line in logs)


def test_registry_id_never_in_failure_response(deps):
    outcome = place_order(order_body(registry_id="NP-000404"), "u", deps)
    assert "NP-000404" not in repr(outcome)
