from decimal import Decimal

import pytest
from botocore.exceptions import ClientError

from grotto.receipts import (DynamoReceiptStore, InMemoryReceiptStore, StoreError, build_receipt,
                             to_public_receipt)
from grotto.shops import SHOPS

EVIDENCE = {"signal": "over_18", "result": True, "issued_at": "a", "expires_at": "b",
            "name": "Rudolph", "registry_id": "NP-000001"}


def make(order_id="1", purchaser="p"):
    return build_receipt(purchaser, order_id, SHOPS["mulled-wine-stall"], 3, "2026-12-01T00:00:00Z", EVIDENCE)


def test_build_receipt_computes_money_and_drops_extra_fields():
    r = make()
    assert (r["unit_price"], r["total"], r["quantity"]) == ("4.50", "13.50", 3)
    assert "name" not in r and "registry_id" not in r


def test_build_receipt_missing_evidence_key_raises():
    with pytest.raises(KeyError):
        build_receipt("p", "1", SHOPS["santas-grotto"], 1, "t", {"signal": "x"})


def test_to_public_receipt_strips_purchaser_and_unknown_keys():
    r = make()
    r["extra"] = "x"
    public = to_public_receipt(r)
    assert "purchaser" not in public and "extra" not in public and public["order_id"] == "1"


def test_in_memory_store_scopes_by_purchaser_and_sorts_newest_first():
    s = InMemoryReceiptStore()
    for oid, who in [("001", "a"), ("003", "a"), ("002", "b")]:
        s.put(make(oid, who))
    assert [r["order_id"] for r in s.list_for("a")] == ["003", "001"]
    assert s.list_for("nobody") == []


def test_in_memory_store_returns_copies():
    s = InMemoryReceiptStore()
    s.put(make())
    s.list_for("p")[0]["total"] = "0.00"
    assert s.list_for("p")[0]["total"] == "13.50"


class FakeTable:
    def __init__(self, pages=None, put_error=None, query_error=None):
        self.pages, self.put_error, self.query_error = pages or [{"Items": []}], put_error, query_error
        self.put_kwargs, self.query_calls = None, []

    def put_item(self, **kw):
        if self.put_error:
            raise self.put_error
        self.put_kwargs = kw

    def query(self, **kw):
        self.query_calls.append(dict(kw))
        if self.query_error:
            raise self.query_error
        return self.pages[len(self.query_calls) - 1]


def client_error(code="ProvisionedThroughputExceededException"):
    return ClientError({"Error": {"Code": code, "Message": "NP-000001 secret item data"}}, "Op")


def test_dynamo_put_uses_overwrite_guard():
    t = FakeTable()
    DynamoReceiptStore(t).put(make())
    assert t.put_kwargs["ConditionExpression"] == "attribute_not_exists(order_id)"


@pytest.mark.parametrize("code", ["ConditionalCheckFailedException", "ProvisionedThroughputExceededException", "AccessDeniedException"])
def test_dynamo_put_errors_become_store_error_without_item_data(code):
    with pytest.raises(StoreError) as info:
        DynamoReceiptStore(FakeTable(put_error=client_error(code))).put(make())
    assert "NP-000001" not in str(info.value) and info.value.__cause__ is None


def test_dynamo_list_follows_pagination_and_converts_quantity():
    pages = [{"Items": [{**make("2"), "quantity": Decimal(3)}], "LastEvaluatedKey": {"k": 1}},
             {"Items": [{**make("1"), "quantity": Decimal(1)}]}]
    t = FakeTable(pages=pages)
    items = DynamoReceiptStore(t).list_for("p")
    assert [i["order_id"] for i in items] == ["2", "1"]
    assert all(type(i["quantity"]) is int for i in items)
    assert len(t.query_calls) == 2 and t.query_calls[1]["ExclusiveStartKey"] == {"k": 1}


def test_dynamo_list_empty():
    assert DynamoReceiptStore(FakeTable()).list_for("p") == []


def test_dynamo_list_error_becomes_store_error():
    with pytest.raises(StoreError):
        DynamoReceiptStore(FakeTable(query_error=client_error())).list_for("p")
