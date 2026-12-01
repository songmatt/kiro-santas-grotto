from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class ShopConfig:
    shop: str
    item: str
    unit_price_pence: int
    max_quantity: int
    signal: str
    scope: str


SHOPS = MappingProxyType({
    "mulled-wine-stall": ShopConfig("mulled-wine-stall", "Mulled wine", 450, 6, "over_18", "signals/over_18"),
    "santas-grotto": ShopConfig("santas-grotto", "Grotto visit", 1200, 4, "on_nice_list", "signals/on_nice_list"),
})


def pounds(pence: int) -> str:
    return f"{pence // 100}.{pence % 100:02d}"


def get_shop(shop):
    if not isinstance(shop, str):
        return None
    return SHOPS.get(shop)
