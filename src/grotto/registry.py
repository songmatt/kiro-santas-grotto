from typing import Protocol


class UnknownCitizen(Exception):
    pass


class RegistryUnavailable(Exception):
    pass


class RegistryError(Exception):
    pass


class RegistryClient(Protocol):
    def request_signal(self, shop, registry_id: str) -> dict: ...
