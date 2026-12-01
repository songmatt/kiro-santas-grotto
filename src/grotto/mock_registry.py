from datetime import datetime, timedelta, timezone

from .registry import RegistryUnavailable, UnknownCitizen


class MockRegistry:
    def request_signal(self, shop, registry_id: str) -> dict:
        if registry_id == "NP-000404":
            raise UnknownCitizen()
        if registry_id == "NP-000503":
            raise RegistryUnavailable()
        issued = datetime.now(timezone.utc).replace(microsecond=0)
        signal = "over_18" if shop.signal == "on_nice_list" else "on_nice_list"
        return {
            "signal": signal if registry_id == "NP-000999" else shop.signal,
            "result": registry_id != "NP-000002",
            "issued_at": issued.isoformat().replace("+00:00", "Z"),
            "expires_at": (issued + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        }
