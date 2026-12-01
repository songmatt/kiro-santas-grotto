import json
from datetime import datetime

import pytest

from grotto.logging_safe import logger
from grotto.mock_registry import MockRegistry
from grotto.registry import RegistryUnavailable, UnknownCitizen
from grotto.shops import SHOPS, get_shop, pounds

GROTTO, STALL = SHOPS["santas-grotto"], SHOPS["mulled-wine-stall"]


@pytest.mark.parametrize("rid,result", [("NP-000001", True), ("NP-000002", False), ("NP-000123", True), ("NP-999998", True)])
def test_mock_results(rid, result):
    r = MockRegistry().request_signal(GROTTO, rid)
    assert r["result"] is result and r["signal"] == "on_nice_list"


def test_mock_uses_each_shops_signal():
    assert MockRegistry().request_signal(STALL, "NP-000001")["signal"] == "over_18"


def test_mock_special_ids_raise():
    with pytest.raises(UnknownCitizen):
        MockRegistry().request_signal(GROTTO, "NP-000404")
    with pytest.raises(RegistryUnavailable):
        MockRegistry().request_signal(GROTTO, "NP-000503")


@pytest.mark.parametrize("shop", [GROTTO, STALL])
def test_mock_wrong_signal_differs_from_requested(shop):
    assert MockRegistry().request_signal(shop, "NP-000999")["signal"] != shop.signal


def test_mock_expiry_is_one_hour_after_issue_in_utc():
    r = MockRegistry().request_signal(GROTTO, "NP-000001")
    issued, expires = (datetime.fromisoformat(r[k].replace("Z", "+00:00")) for k in ("issued_at", "expires_at"))
    assert (expires - issued).total_seconds() == 3600 and r["issued_at"].endswith("Z")


def test_shop_config_is_immutable_and_correct():
    assert (STALL.unit_price_pence, STALL.max_quantity, STALL.signal) == (450, 6, "over_18")
    assert (GROTTO.unit_price_pence, GROTTO.max_quantity, GROTTO.signal) == (1200, 4, "on_nice_list")
    with pytest.raises(TypeError):
        SHOPS["new"] = STALL
    with pytest.raises(Exception):
        GROTTO.unit_price_pence = 1


@pytest.mark.parametrize("value", [None, 1, [], {}, ["santas-grotto"], b"santas-grotto", "", "x"])
def test_get_shop_rejects_non_strings_and_unknown(value):
    assert get_shop(value) is None


@pytest.mark.parametrize("pence,text", [(0, "0.00"), (5, "0.05"), (450, "4.50"), (1200, "12.00"), (4800, "48.00"), (100000, "1000.00")])
def test_pounds(pence, text):
    assert pounds(pence) == text


def test_logger_redacts_registry_ids_and_drops_unknown_fields(logs):
    logger.info({"event": "x NP-123456 y", "reason": "NP-000001NP-000002", "registry_id": "NP-999999", "body": "secret"})
    line = json.loads(logs[0])
    assert "NP-" not in logs[0] and "secret" not in logs[0] and "registry_id" not in line
    assert line["event"] == "x [redacted] y"


def test_logger_error_level_and_non_string_values(logs):
    logger.error({"event": "e", "order_id": 5})
    assert json.loads(logs[0]) == {"level": "error", "event": "e", "order_id": 5}
