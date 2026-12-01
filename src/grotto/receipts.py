from typing import Protocol

RECEIPT_KEYS = ("purchaser", "order_id", "shop", "item", "quantity", "unit_price",
                "total", "created_at", "signal", "result", "issued_at", "expires_at")


class StoreError(Exception):
    pass


class ReceiptStore(Protocol):
    def put(self, receipt: dict) -> None: ...
    def list_for(self, purchaser: str) -> list[dict]: ...


def build_receipt(purchaser, order_id, shop, quantity, created_at, evidence) -> dict:
    """Copies only the allowed attributes; extra Registry fields are dropped."""
    unit = shop.unit_price_pence
    from .shops import pounds
    return {
        "purchaser": purchaser,
        "order_id": order_id,
        "shop": shop.shop,
        "item": shop.item,
        "quantity": quantity,
        "unit_price": pounds(unit),
        "total": pounds(unit * quantity),
        "created_at": created_at,
        "signal": evidence["signal"],
        "result": evidence["result"],
        "issued_at": evidence["issued_at"],
        "expires_at": evidence["expires_at"],
    }


def to_public_receipt(receipt: dict) -> dict:
    return {k: v for k, v in receipt.items() if k in RECEIPT_KEYS and k != "purchaser"}


class InMemoryReceiptStore:
    def __init__(self):
        self.items = []

    def put(self, receipt):
        self.items.append(dict(receipt))

    def list_for(self, purchaser):
        return sorted((dict(r) for r in self.items if r["purchaser"] == purchaser),
                      key=lambda r: r["order_id"], reverse=True)


class DynamoReceiptStore:
    def __init__(self, table):
        self._table = table

    def put(self, receipt):
        from botocore.exceptions import ClientError
        try:
            self._table.put_item(Item=receipt, ConditionExpression="attribute_not_exists(order_id)")
        except ClientError:
            raise StoreError() from None

    def list_for(self, purchaser):
        from boto3.dynamodb.conditions import Key
        from botocore.exceptions import ClientError
        items, kwargs = [], {"KeyConditionExpression": Key("purchaser").eq(purchaser),
                             "ScanIndexForward": False}
        try:
            while True:
                page = self._table.query(**kwargs)
                items.extend(page["Items"])
                if "LastEvaluatedKey" not in page:
                    break
                kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        except ClientError:
            raise StoreError() from None
        for item in items:
            item["quantity"] = int(item["quantity"])
        return items
