from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

import httpx
import pytest
from starlette.datastructures import Headers as StarletteHeaders
from werkzeug.datastructures import EnvironHeaders
from werkzeug.datastructures import Headers as WerkzeugHeaders

from isent import Isent, webhooks
from isent.webhooks import (
    WEBHOOK_EVENT_TYPES,
    ContactUpdatedEvent,
    DomainCreatedEvent,
    EmailBouncedEvent,
    EmailDeliveredEvent,
    EmailFailedEvent,
    EmailReceivedEvent,
    UnknownWebhookEvent,
    WebhookVerificationError,
)

ROOT = Path(__file__).resolve().parents[2]
VECTORS = json.loads((ROOT / "tests" / "contract" / "webhook-vectors.json").read_text())
SECRET = VECTORS["secret"]
NOW = 1_764_720_000


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [float(NOW)]
    monkeypatch.setattr(webhooks, "_now", lambda: now[0])
    return now


def signed(payload: str | bytes, *, id: str = "msg_1", timestamp: int = NOW, secret: str = SECRET) -> dict[str, str]:
    return {
        "webhook-id": id,
        "webhook-timestamp": str(timestamp),
        "webhook-signature": webhooks.sign(id=id, timestamp=timestamp, payload=payload, secret=secret),
    }


class TestSharedVectors:
    def test_are_what_they_claim_checked_with_hmac(self) -> None:
        key = base64.b64decode(SECRET.removeprefix("whsec_"))
        case = VECTORS["cases"][0]
        headers = case["headers"]
        message = f"{headers['webhook-id']}.{headers['webhook-timestamp']}.{case['payload']}".encode()
        digest = base64.b64encode(hmac.new(key, message, hashlib.sha256).digest()).decode()
        assert headers["webhook-signature"] == f"v1,{digest}"

    @pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["name"] for c in VECTORS["cases"]])
    def test_case(self, case: dict[str, Any], clock: list[float]) -> None:
        clock[0] = case["now"]
        if case["expect"] == "valid":
            event = webhooks.verify(case["payload"], case["headers"], SECRET, tolerance=VECTORS["tolerance"])
            assert event.type == json.loads(case["payload"])["type"]
            # bytes in, the same event out
            assert webhooks.verify(case["payload"].encode(), case["headers"], SECRET) == event
        else:
            with pytest.raises(WebhookVerificationError) as error:
                webhooks.verify(case["payload"], case["headers"], SECRET, tolerance=VECTORS["tolerance"])
            assert error.value.reason == case["expect"]


class TestVerify:
    def test_signs_like_hmac_sha256(self) -> None:
        key = base64.b64decode(SECRET.removeprefix("whsec_"))
        expected = base64.b64encode(hmac.new(key, b"msg_1.1.{}", hashlib.sha256).digest()).decode()
        assert webhooks.sign(id="msg_1", timestamp=1, payload="{}", secret=SECRET) == f"v1,{expected}"
        assert webhooks.sign(id="msg_1", timestamp=1, payload=b"{}", secret=SECRET.removeprefix("whsec_")) == (
            f"v1,{expected}"
        )

    def test_returns_the_typed_event_with_your_data_as_given(self, clock: list[float]) -> None:
        payload = json.dumps(
            {
                "type": "contact.updated",
                "created_at": "2025-12-03T00:00:00.000Z",
                "data": {
                    "object": "contact",
                    "id": "con_1",
                    "email": "amira@example.com",
                    "first_name": "Amira",
                    "last_name": None,
                    "unsubscribed": False,
                    "properties": {"plan_tier": "pro", "signupSource": "ads"},
                    "created_at": "2025-12-01T00:00:00.000Z",
                    "updated_at": "2025-12-03T00:00:00.000Z",
                },
            }
        )
        event = webhooks.verify(payload, signed(payload), SECRET)
        assert isinstance(event, ContactUpdatedEvent)
        assert event.created_at == "2025-12-03T00:00:00.000Z"
        assert event.data.first_name == "Amira"
        assert event.data.properties == {"plan_tier": "pro", "signupSource": "ads"}
        assert event.to_dict() == json.loads(payload)

    def test_keeps_the_delivery_report_and_reads_it(self, clock: list[float]) -> None:
        case = VECTORS["cases"][0]
        clock[0] = case["now"]
        event = webhooks.verify(case["payload"], case["headers"], SECRET)
        assert isinstance(event, EmailDeliveredEvent)
        assert event.data.from_ == "Acme <hello@mail.acme.com>"
        assert event.data.tags[0].value == "welcome"
        assert event.data.event.smtp_response == "250 2.0.0 OK"
        assert event.data.event.to_dict() == {"smtpResponse": "250 2.0.0 OK", "recipients": ["amira@example.com"]}

    def test_narrows_on_type_with_match(self, clock: list[float]) -> None:
        payload = json.dumps(
            {
                "type": "email.bounced",
                "created_at": "2025-12-03T00:00:00Z",
                "data": {
                    "email_id": "em_1",
                    "from": "a@acme.com",
                    "to": ["b@example.com"],
                    "subject": "Hi",
                    "tags": [],
                    "broadcast_id": None,
                    "created_at": "2025-12-03T00:00:00Z",
                    "event": {"bounceType": "Permanent", "bounceSubType": "NoEmail", "diagnostic": "550"},
                },
            }
        )
        match webhooks.verify(payload, signed(payload), SECRET):
            case EmailBouncedEvent(data=data):
                assert data.event.bounce_type == "Permanent"
                assert data.event.bounce_sub_type == "NoEmail"
                assert data.event.recipients is None
            case _:
                pytest.fail("not narrowed")

    @pytest.mark.parametrize(
        ("event", "cls"),
        [
            ({"type": "email.failed", "data": {"email_id": "em_1", "reason": "x"}}, EmailFailedEvent),
            (
                {"type": "domain.created", "data": {"id": "dom_1", "records": [{"record": "spf", "priority": "10"}]}},
                DomainCreatedEvent,
            ),
            (
                {
                    "type": "email.received",
                    "data": {"attachments": [{"filename": "a", "content_type": "b", "size": "3"}]},
                },
                EmailReceivedEvent,
            ),
            ({"type": "email.later", "data": {"x": 1}}, UnknownWebhookEvent),
        ],
    )
    def test_parses_every_kind(self, event: dict[str, Any], cls: type, clock: list[float]) -> None:
        payload = json.dumps({"created_at": "2025-12-03T00:00:00Z", **event})
        parsed = webhooks.verify(payload, signed(payload), SECRET)
        assert type(parsed) is cls
        if isinstance(parsed, DomainCreatedEvent):
            assert parsed.data.records is not None
            assert parsed.data.records[0].priority == 10
        if isinstance(parsed, EmailReceivedEvent):
            assert parsed.data.attachments[0].size == 3
        if isinstance(parsed, UnknownWebhookEvent):
            assert parsed.data == {"x": 1}

    def test_accepts_headers_in_any_case_lists_pairs_and_bytes(self, clock: list[float]) -> None:
        payload = '{"type":"email.sent","created_at":"2025-12-03T00:00:00Z","data":{}}'
        headers = signed(payload)
        title = {k.title(): v for k, v in headers.items()}
        assert webhooks.verify(payload, title, SECRET).type == "email.sent"
        as_lists = {k: [v] for k, v in headers.items()}
        assert webhooks.verify(payload, as_lists, SECRET).type == "email.sent"
        pairs = [(k.upper(), v) for k, v in headers.items()]
        assert webhooks.verify(payload.encode(), pairs, SECRET).type == "email.sent"
        as_bytes = {k: v.encode() for k, v in headers.items()}
        assert webhooks.verify(bytearray(payload.encode()), as_bytes, SECRET).type == "email.sent"

        with pytest.raises(WebhookVerificationError) as dup_id:
            webhooks.verify(payload, {**headers, "webhook-id": ["msg_", "1"]}, SECRET)
        assert dup_id.value.reason == "invalid_signature"

        with pytest.raises(WebhookVerificationError) as dup_ts:
            webhooks.verify(
                payload,
                {**headers, "webhook-timestamp": [headers["webhook-timestamp"], headers["webhook-timestamp"]]},
                SECRET,
            )
        assert dup_ts.value.reason == "invalid_timestamp"

        with pytest.raises(WebhookVerificationError) as coalesced_id:
            webhooks.verify(payload, {**headers, "webhook-id": "msg_1, msg_2"}, SECRET)
        assert coalesced_id.value.reason == "invalid_signature"

        coalesced_sig = {**headers, "webhook-signature": f"v1,AAAA, {headers['webhook-signature']}"}
        assert webhooks.verify(payload, coalesced_sig, SECRET).type == "email.sent"

    def test_honours_a_custom_tolerance(self, clock: list[float]) -> None:
        payload = '{"type":"email.sent","created_at":"","data":{}}'
        headers = signed(payload, timestamp=NOW - 100)
        assert webhooks.verify(payload, headers, SECRET).type == "email.sent"
        with pytest.raises(WebhookVerificationError) as error:
            webhooks.verify(payload, headers, SECRET, tolerance=99)
        assert error.value.reason == "timestamp_too_old"

    @pytest.mark.parametrize(
        ("payload", "headers", "secret", "reason"),
        [
            ("{}", {"webhook-id": "a", "webhook-timestamp": str(NOW)}, SECRET, "missing_headers"),
            (
                "{}",
                {"webhook-id": "a", "webhook-timestamp": "12.5", "webhook-signature": "v1,x"},
                SECRET,
                "invalid_timestamp",
            ),
            (
                "{}",
                {"webhook-id": "a", "webhook-timestamp": f"{NOW}\n", "webhook-signature": "v1,x"},
                SECRET,
                "invalid_timestamp",
            ),
            (
                "{}",
                {"webhook-id": "a", "webhook-timestamp": str(NOW), "webhook-signature": "v1,x"},
                "whsec_",
                "invalid_secret",
            ),
            (
                "{}",
                {"webhook-id": "a", "webhook-timestamp": str(NOW), "webhook-signature": "v1,x"},
                "whsec_!!",
                "invalid_secret",
            ),
            (
                "{}",
                {"webhook-id": "a", "webhook-timestamp": str(NOW), "webhook-signature": "v1,!! v2,abc v1"},
                SECRET,
                "invalid_signature",
            ),
        ],
    )
    def test_rejects(self, payload: str, headers: dict[str, str], secret: str, reason: str, clock: list[float]) -> None:
        with pytest.raises(WebhookVerificationError) as error:
            webhooks.verify(payload, headers, secret)
        assert error.value.reason == reason

    @pytest.mark.parametrize("payload", ["not json", "[1]", '{"type": 1}'])
    def test_rejects_a_signed_payload_that_is_not_an_event(self, payload: str, clock: list[float]) -> None:
        with pytest.raises(WebhookVerificationError) as error:
            webhooks.verify(payload, signed(payload), SECRET)
        assert error.value.reason == "invalid_payload"

    def test_the_client_verifies_too(self, clock: list[float]) -> None:
        payload = '{"type":"domain.deleted","created_at":"","data":{"id":"dom_1"}}'
        with Isent("is_test_x") as isent:
            event = isent.webhooks.verify(payload, signed(payload), SECRET)
        assert isinstance(event, webhooks.DomainDeletedEvent)
        assert event.data.id == "dom_1"

    def test_knows_the_17_event_types(self) -> None:
        assert len(WEBHOOK_EVENT_TYPES) == 17


PAYLOAD = '{"type":"email.sent","created_at":"2025-12-03T00:00:00Z","data":{}}'


def header_pairs() -> list[tuple[str, str]]:
    return [("Content-Type", "application/json"), *signed(PAYLOAD).items()]


class TestHeaderForms:
    @pytest.mark.parametrize(
        "make",
        [
            pytest.param(lambda: iter(header_pairs()), id="iterator"),
            pytest.param(lambda: (pair for pair in header_pairs()), id="generator"),
            pytest.param(lambda: header_pairs(), id="list of pairs"),
            pytest.param(lambda: tuple(header_pairs()), id="tuple of pairs"),
            pytest.param(lambda: iter([(k.encode(), v.encode()) for k, v in header_pairs()]), id="ASGI bytes pairs"),
            pytest.param(lambda: dict(header_pairs()), id="dict"),
            pytest.param(lambda: {k.upper(): [v] for k, v in header_pairs()}, id="dict of lists"),
            pytest.param(lambda: MappingProxyType(dict(header_pairs())), id="MappingProxyType"),
            pytest.param(lambda: httpx.Headers(header_pairs()), id="httpx.Headers"),
            pytest.param(
                lambda: StarletteHeaders(raw=[(k.lower().encode(), v.encode()) for k, v in header_pairs()]),
                id="Starlette Headers",
            ),
            pytest.param(lambda: WerkzeugHeaders(header_pairs()), id="werkzeug Headers"),
            pytest.param(
                lambda: EnvironHeaders({"HTTP_" + k.upper().replace("-", "_"): v for k, v in header_pairs()}),
                id="werkzeug EnvironHeaders",
            ),
            pytest.param(lambda: django_headers(header_pairs()), id="Django HttpHeaders"),
        ],
    )
    def test_reads_every_header_form_once(self, make: Callable[[], Any], clock: list[float]) -> None:
        assert webhooks.verify(PAYLOAD, make(), SECRET).type == "email.sent"

    def test_a_one_shot_iterator_is_read_once(self, clock: list[float]) -> None:
        reads: list[str] = []

        def pairs() -> Iterator[tuple[str, str]]:
            for name, value in header_pairs():
                reads.append(name)
                yield name, value

        assert webhooks.verify(PAYLOAD, pairs(), SECRET).type == "email.sent"
        assert len(reads) == len(header_pairs())

    @pytest.mark.parametrize("form", ["pairs", "httpx", "starlette", "werkzeug"])
    def test_tries_every_repeated_signature_header(self, form: str, clock: list[float]) -> None:
        headers = signed(PAYLOAD)
        pairs = [
            ("webhook-id", headers["webhook-id"]),
            ("webhook-timestamp", headers["webhook-timestamp"]),
            ("webhook-signature", "v1,c29tZXRoaW5nIGVsc2U="),
            ("webhook-signature", headers["webhook-signature"]),
        ]
        made: Any = {
            "pairs": lambda: iter(pairs),
            "httpx": lambda: httpx.Headers(pairs),
            "starlette": lambda: StarletteHeaders(raw=[(k.encode(), v.encode()) for k, v in pairs]),
            "werkzeug": lambda: WerkzeugHeaders(pairs),
        }[form]()
        assert webhooks.verify(PAYLOAD, made, SECRET).type == "email.sent"

    def test_a_repeated_id_is_rejected(self, clock: list[float]) -> None:
        headers = signed(PAYLOAD)
        for pairs in (
            [*headers.items(), ("webhook-id", "msg_other")],
            [("webhook-id", "msg_other"), *headers.items()],
        ):
            with pytest.raises(WebhookVerificationError) as error:
                webhooks.verify(PAYLOAD, pairs, SECRET)
            assert error.value.reason == "invalid_signature"


def django_headers(pairs: list[tuple[str, str]]) -> Mapping[str, str]:
    from django.http.request import HttpHeaders

    return HttpHeaders({"HTTP_" + k.upper().replace("-", "_"): v for k, v in pairs})
