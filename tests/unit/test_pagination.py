from __future__ import annotations

from typing import Any

import pytest

from isent import AsyncIsent, Email, Isent, IsentError, WebhookDelivery

from .conftest import Stub, api_error, json_response


def page(ids: list[str], has_more: bool, **extra: Any) -> dict[str, Any]:
    return {"object": "list", "has_more": has_more, "data": [{"id": i, "object": "email", **extra} for i in ids]}


def test_walks_every_page_with_the_last_id_as_after(client: Isent, stub: Stub) -> None:
    stub.queue(
        json_response(body=page(["em_3", "em_2"], True)),
        json_response(body=page(["em_1"], True)),
        json_response(body=page(["em_0"], False)),
    )
    emails = list(client.emails.iterate(limit=2))
    assert [e.id for e in emails] == ["em_3", "em_2", "em_1", "em_0"]
    assert all(isinstance(e, Email) for e in emails)
    assert [dict(r.url.params) for r in stub.requests] == [
        {"limit": "2"},
        {"limit": "2", "after": "em_2"},
        {"limit": "2", "after": "em_1"},
    ]


def test_starts_after_the_given_id_and_keeps_the_filters(client: Isent, stub: Stub) -> None:
    stub.queue(json_response(body=page(["con_1"], False)))
    list(client.contacts.iterate(search="acme", segment_id="seg_1", after="con_9"))
    assert dict(stub.last.url.params) == {"search": "acme", "segment_id": "seg_1", "after": "con_9"}
    stub.queue(json_response(body=page(["sup_1"], False)))
    list(client.suppressions.iterate(reason="complaint"))
    assert dict(stub.last.url.params) == {"reason": "complaint"}


def test_is_lazy_and_can_stop_early(client: Isent, stub: Stub) -> None:
    stub.queue(json_response(body=page(["bc_2", "bc_1"], True)))
    iterator = client.broadcasts.iterate()
    assert stub.requests == []
    assert next(iterator).id == "bc_2"
    assert len(stub.requests) == 1


def test_stops_on_an_empty_page_even_if_has_more(client: Isent, stub: Stub) -> None:
    stub.queue(json_response(body=page([], True)))
    assert list(client.emails.iterate()) == []
    assert len(stub.requests) == 1


def test_raises_the_error_of_a_failed_page(client: Isent, stub: Stub) -> None:
    stub.queue(json_response(body=page(["em_1"], True)), api_error(401, "invalid_api_key"))
    iterator = client.emails.iterate()
    assert next(iterator).id == "em_1"
    with pytest.raises(IsentError) as error:
        next(iterator)
    assert error.value.name == "invalid_api_key"


def test_pages_one_webhook_endpoints_deliveries_keeping_each_payload(client: Isent, stub: Stub) -> None:
    payload = {
        "type": "contact.updated",
        "created_at": "2025-12-03T00:00:00Z",
        "data": {"properties": {"plan_tier": 1}},
    }
    stub.queue(json_response(body=page(["del_1"], False, payload=payload)))
    (delivery,) = client.webhooks.deliveries.iterate("wh 1", limit=1)
    assert isinstance(delivery, WebhookDelivery)
    assert delivery.payload == payload
    assert stub.last.url.raw_path == b"/v1/webhooks/wh%201/deliveries?limit=1"


def test_a_page_is_iterable(client: Isent, stub: Stub) -> None:
    stub.queue(json_response(body=page(["em_2", "em_1"], True)))
    result = client.emails.list()
    assert result.has_more is True
    assert len(result) == 2
    assert [e.id for e in result] == ["em_2", "em_1"]
    assert result.last_response is not None


async def test_async_iterate(aclient: AsyncIsent, stub: Stub) -> None:
    stub.queue(json_response(body=page(["em_2"], True)), json_response(body=page(["em_1"], False)))
    ids = [email.id async for email in aclient.emails.iterate(limit=1)]
    assert ids == ["em_2", "em_1"]
    assert stub.last.url.params["after"] == "em_2"
    for iterate in (
        aclient.contacts.iterate,
        aclient.broadcasts.iterate,
        aclient.suppressions.iterate,
    ):
        stub.queue(json_response(body=page(["x_1"], False)))
        assert [item.id async for item in iterate()] == ["x_1"]
    stub.queue(json_response(body=page(["del_1"], False)))
    assert [d.id async for d in aclient.webhooks.deliveries.iterate("wh_1")] == ["del_1"]
