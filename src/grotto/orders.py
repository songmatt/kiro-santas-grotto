import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .logging_safe import logger
from .receipts import StoreError, build_receipt, to_public_receipt
from .registry import RegistryError, RegistryUnavailable, UnknownCitizen
from .shops import get_shop

_REGISTRY_ID = re.compile(r"NP-[0-9]{6}")


@dataclass(frozen=True)
class Allowed:
    receipt: dict


@dataclass(frozen=True)
class Refused:
    reason: str = "not_eligible"


@dataclass(frozen=True)
class Failed:
    reason: str


@dataclass(frozen=True)
class Deps:
    registry: object
    store: object
    now: Callable[[], datetime]
    new_id: Callable[[], str]


def _valid_evidence(ev, signal) -> bool:
    return (isinstance(ev, dict) and ev.get("signal") == signal and type(ev.get("result")) is bool
            and isinstance(ev.get("issued_at"), str) and isinstance(ev.get("expires_at"), str))


def _failed(shop, reason):
    logger.error({"event": "order", "shop": shop.shop, "outcome": "error", "reason": reason})
    return Failed(reason)


def place_order(body, purchaser, deps):
    if not isinstance(body, dict):
        return Failed("bad_input")
    shop = get_shop(body.get("shop"))
    registry_id = body.get("registry_id")
    quantity = body.get("quantity")
    if (shop is None or not isinstance(registry_id, str) or not _REGISTRY_ID.fullmatch(registry_id)
            or type(quantity) is not int or not 1 <= quantity <= shop.max_quantity):
        return Failed("bad_input")
    try:
        evidence = deps.registry.request_signal(shop, registry_id)
        if not _valid_evidence(evidence, shop.signal):
            logger.error({"event": "order", "shop": shop.shop, "outcome": "error", "reason": "registry_error"})
            return Failed("registry_error")
        if not evidence["result"]:
            logger.info({"event": "order", "shop": shop.shop, "outcome": "refused"})
            return Refused()
        receipt = build_receipt(purchaser, deps.new_id(), shop, quantity,
                                deps.now().isoformat().replace("+00:00", "Z"), evidence)
        deps.store.put(receipt)
    except UnknownCitizen:
        return _failed(shop, "unknown_citizen")
    except RegistryUnavailable:
        return _failed(shop, "registry_unavailable")
    except RegistryError:
        return _failed(shop, "registry_error")
    except StoreError:
        return _failed(shop, "internal_error")
    logger.info({"event": "order", "shop": shop.shop, "outcome": "allowed", "order_id": receipt["order_id"]})
    public = to_public_receipt(receipt)
    for k in ("signal", "result", "issued_at", "expires_at"):
        public.pop(k)
    return Allowed(public)
