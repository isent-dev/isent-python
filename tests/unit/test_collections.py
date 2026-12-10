"""Every parameter typed Mapping, Iterable or Sequence is sent as plain JSON, whatever collection you pass.

Each case is called with mappings as ``UserDict`` or ``MappingProxyType`` (nested ones too) and lists as tuples or
generators, and must put the same JSON on the wire as with dicts and lists.
"""

from __future__ import annotations

import json
import uuid
from collections import UserDict
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import Any

import httpx
import pytest

from isent import AsyncIsent, Isent, IsentError, _core

from .conftest import Stub, api_error, json_response

M = Callable[[dict[str, Any]], Mapping[str, Any]]
S = Callable[[list[Any]], Iterable[Any]]


@dataclass(frozen=True)
class Case:
    id: str
    call: Callable[[Any, M, S], Any]
    body: Any
    path: str


def gen(items: list[Any]) -> Iterator[Any]:
    return (item for item in items)


MAPPINGS: dict[str, M] = {"UserDict": UserDict, "MappingProxyType": MappingProxyType}
SEQUENCES: dict[str, S] = {"tuple": tuple, "generator": gen}

TAGS = [{"name": "category", "value": "billing"}]
TEMPLATE = {"id": "welcome", "variables": {"first_name": "Amira", "orderTotal": 12}}
TOPICS = [{"id": "top_1", "subscribed": True}, {"id": "top_2", "subscribed": False}]
PROPERTIES = {"plan_tier": "pro", "seats": 3, "flags": {"beta": True}}
FILTER = {"all": [{"property": "plan_tier", "operator": "eq", "value": "pro"}], "any": []}
VARIABLES = [{"key": "first_name", "type": "string", "fallback": "there"}, {"key": "total", "type": "number"}]
PAYLOAD = {"order_id": "o_1", "lineItems": [{"sku_code": "a", "qty": 2}], "meta": {"source": "web"}}


def nested(m: M, s: S, value: Any) -> Any:
    """The value rebuilt with the given collection types, all the way down."""
    if isinstance(value, dict):
        return m({k: nested(m, s, v) for k, v in value.items()})
    if isinstance(value, list):
        return s([nested(m, s, v) for v in value])
    return value


CASES = [
    Case(
        "emails.send",
        lambda c, m, s: c.emails.send(
            to=s(["a@example.com", "b@example.com"]),
            cc=s(["c@example.com"]),
            bcc=s(["d@example.com"]),
            reply_to=s(["e@example.com"]),
            tags=nested(m, s, TAGS),
            headers=m({"X-Entity-Ref-ID": "42"}),
            template=nested(m, s, TEMPLATE),
            attachments=s([m({"filename": "a.txt", "content": "aGk="})]),
        ),
        {
            "to": ["a@example.com", "b@example.com"],
            "cc": ["c@example.com"],
            "bcc": ["d@example.com"],
            "reply_to": ["e@example.com"],
            "tags": TAGS,
            "headers": {"X-Entity-Ref-ID": "42"},
            "template": TEMPLATE,
            "attachments": [{"filename": "a.txt", "content": "aGk="}],
        },
        "/emails",
    ),
    Case(
        "emails.send headers as httpx.Headers",
        lambda c, m, s: c.emails.send(to="a@example.com", text="Hi", headers=httpx.Headers({"X-Ref": "1"})),
        {"to": ["a@example.com"], "text": "Hi", "headers": {"x-ref": "1"}},
        "/emails",
    ),
    Case(
        "emails.batch",
        lambda c, m, s: c.emails.batch(
            s(
                [
                    m({"from_": "a@acme.com", "to": s(["b@example.com"]), "text": "Hi", "tags": nested(m, s, TAGS)}),
                    m({"to": "c@example.com", "headers": m({"X-Ref": "1"}), "template": nested(m, s, TEMPLATE)}),
                ]
            )
        ),
        [
            {"from": "a@acme.com", "to": ["b@example.com"], "text": "Hi", "tags": TAGS},
            {"to": ["c@example.com"], "headers": {"X-Ref": "1"}, "template": TEMPLATE},
        ],
        "/emails/batch",
    ),
    Case(
        "contacts.create",
        lambda c, m, s: c.contacts.create(
            email="a@example.com",
            properties=nested(m, s, PROPERTIES),
            topics=nested(m, s, TOPICS),
            segment_ids=s(["seg_1", "seg_2"]),
        ),
        {"email": "a@example.com", "properties": PROPERTIES, "topics": TOPICS, "segment_ids": ["seg_1", "seg_2"]},
        "/contacts",
    ),
    Case(
        "contacts.update",
        lambda c, m, s: c.contacts.update("con_1", properties=nested(m, s, PROPERTIES), topics=nested(m, s, TOPICS)),
        {"properties": PROPERTIES, "topics": TOPICS},
        "/contacts/con_1",
    ),
    Case(
        "contacts.topics.update",
        lambda c, m, s: c.contacts.topics.update("con_1", nested(m, s, TOPICS)),
        TOPICS,
        "/contacts/con_1/topics",
    ),
    Case(
        "segments.create",
        lambda c, m, s: c.segments.create(name="Pro", filter=nested(m, s, FILTER)),
        {"name": "Pro", "filter": FILTER},
        "/segments",
    ),
    Case(
        "segments.update",
        lambda c, m, s: c.segments.update("seg_1", filter=nested(m, s, FILTER)),
        {"filter": FILTER},
        "/segments/seg_1",
    ),
    Case(
        "segments.contacts.add",
        lambda c, m, s: c.segments.contacts.add("seg_1", contact_ids=s(["con_1"]), emails=s(["a@example.com"])),
        {"contact_ids": ["con_1"], "emails": ["a@example.com"]},
        "/segments/seg_1/contacts",
    ),
    Case(
        "templates.create",
        lambda c, m, s: c.templates.create(name="Welcome", variables=nested(m, s, VARIABLES)),
        {"name": "Welcome", "variables": VARIABLES},
        "/templates",
    ),
    Case(
        "templates.update",
        lambda c, m, s: c.templates.update("tpl_1", variables=nested(m, s, VARIABLES)),
        {"variables": VARIABLES},
        "/templates/tpl_1",
    ),
    Case(
        "webhooks.create",
        lambda c, m, s: c.webhooks.create(url="https://acme.com/hook", events=s(["email.sent", "email.bounced"])),
        {"url": "https://acme.com/hook", "events": ["email.sent", "email.bounced"]},
        "/webhooks",
    ),
    Case(
        "webhooks.update",
        lambda c, m, s: c.webhooks.update("wh_1", events=s(["contact.created"])),
        {"events": ["contact.created"]},
        "/webhooks/wh_1",
    ),
    Case(
        "events.send",
        lambda c, m, s: c.events.send(event="order.paid", email="a@example.com", payload=nested(m, s, PAYLOAD)),
        {"event": "order.paid", "email": "a@example.com", "payload": PAYLOAD},
        "/events",
    ),
]

COMBOS = [(mn, sn) for mn in MAPPINGS for sn in SEQUENCES]


@pytest.mark.parametrize(("m_name", "s_name"), COMBOS)
@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_sync(client: Isent, stub: Stub, case: Case, m_name: str, s_name: str) -> None:
    case.call(client, MAPPINGS[m_name], SEQUENCES[s_name])
    assert stub.last.url.path == "/v1" + case.path
    assert stub.body() == case.body


@pytest.mark.parametrize(("m_name", "s_name"), COMBOS)
@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
async def test_async(aclient: AsyncIsent, stub: Stub, case: Case, m_name: str, s_name: str) -> None:
    async def run() -> None:
        await case.call(aclient, MAPPINGS[m_name], SEQUENCES[s_name])

    await run()
    assert stub.last.url.path == "/v1" + case.path
    assert stub.body() == case.body


def test_client_and_call_headers_take_any_mapping(stub: Stub) -> None:
    http = httpx.Client(transport=httpx.MockTransport(stub.handle))
    isent = Isent("is_test_x", base_url="https://api.test/v1", http_client=http, headers=MappingProxyType({"X-A": "1"}))
    isent.domains.list(request_options={"headers": httpx.Headers({"X-B": "2"})})
    isent.domains.list(request_options={"headers": UserDict({"X-C": "3"})})
    assert stub.requests[0].headers["x-a"] == "1"
    assert stub.requests[0].headers["x-b"] == "2"
    assert stub.requests[1].headers["x-c"] == "3"
    http.close()


def test_empty_attachments_from_a_generator_are_left_out(client: Isent, stub: Stub) -> None:
    client.emails.send(to="a@example.com", text="Hi", attachments=gen([]))
    assert "attachments" not in stub.body()


class Plan(Enum):
    PRO = "pro"


class Seats(Enum):
    TEN = 10


def test_to_json_converts_values_by_the_specs_formats() -> None:
    value = {
        "when": datetime(2030, 1, 1, 9, 30),
        "aware": datetime(2030, 1, 1, 9, tzinfo=timezone.utc),
        "day": date(2030, 1, 2),
        "plan": Plan.PRO,
        Plan.PRO: Seats.TEN,
        "price": Decimal("12.50"),
        "count": Decimal("3"),
        "id": uuid.UUID("01890a5d-ac96-774b-bcce-b302099a8057"),
        "set": frozenset({1}),
        "nested": MappingProxyType({"list": (1, 2)}),
    }
    assert _core.to_json(value) == {
        "when": "2030-01-01T09:30:00+00:00",
        "aware": "2030-01-01T09:00:00+00:00",
        "day": "2030-01-02",
        "plan": "pro",
        "pro": 10,
        "price": 12.5,
        "count": 3,
        "id": "01890a5d-ac96-774b-bcce-b302099a8057",
        "set": [1],
        "nested": {"list": [1, 2]},
    }


def test_to_json_refuses_what_json_cannot_hold() -> None:
    with pytest.raises(TypeError, match="base64"):
        _core.to_json({"content": b"hi"})
    with pytest.raises(TypeError, match="object cannot be sent"):
        _core.to_json({"x": object()})


def test_query_values_use_the_same_formats(client: Isent, stub: Stub) -> None:
    client.contacts.list(segment_id=Plan.PRO)  # type: ignore[arg-type]
    assert stub.last.url.params["segment_id"] == "pro"


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_one_shot_iterators_are_read_once_and_resent_whole_on_retry(client: Isent, stub: Stub, case: Case) -> None:
    """Every Iterable parameter given as a one-shot iterator, nested ones too: the body is built once, so a retry
    (the idempotent sends retry a 503) sends it whole again."""
    stub.queue(api_error(503), json_response())
    if case.id.startswith(("emails.send", "emails.batch", "events.send")):
        case.call(client, UserDict, gen)
        assert [json.loads(r.content) for r in stub.requests] == [case.body, case.body]
    else:
        with pytest.raises(IsentError):
            case.call(client, UserDict, gen)
        assert [json.loads(r.content) for r in stub.requests] == [case.body]
