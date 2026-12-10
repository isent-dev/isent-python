"""Verify the webhooks isent sends (Standard Webhooks) and read their typed events.

    from isent import webhooks

    event = webhooks.verify(request.body, request.headers, secret="whsec_...")

The signature is ``v1,<base64 HMAC-SHA256>`` of ``{webhook-id}.{webhook-timestamp}.{body}``, keyed with the
base64-decoded part of the ``whsec_`` secret.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import time
from collections.abc import Iterable, Mapping
from typing import Any, Literal, Union

from ._webhook_events import (
    WEBHOOK_EVENT_TYPES,
    BounceReport,
    ClickReport,
    ComplaintReport,
    ContactCreatedEvent,
    ContactDeletedEvent,
    ContactUpdatedEvent,
    DelayReport,
    DeliveryReport,
    DomainCreatedEvent,
    DomainDeletedEvent,
    DomainUpdatedEvent,
    EmailBouncedData,
    EmailBouncedEvent,
    EmailClickedData,
    EmailClickedEvent,
    EmailComplainedData,
    EmailComplainedEvent,
    EmailDeliveredData,
    EmailDeliveredEvent,
    EmailDeliveryDelayedData,
    EmailDeliveryDelayedEvent,
    EmailEventData,
    EmailFailedData,
    EmailFailedEvent,
    EmailOpenedData,
    EmailOpenedEvent,
    EmailReceivedData,
    EmailReceivedEvent,
    EmailScheduledData,
    EmailScheduledEvent,
    EmailSentEvent,
    EmailSuppressedData,
    EmailSuppressedEvent,
    FailureReport,
    InboundAttachment,
    OpenReport,
    UnknownWebhookEvent,
    WebhookEvent,
    WebhookEventType,
    parse_event,
)

__all__ = [
    "BounceReport",
    "ClickReport",
    "ComplaintReport",
    "ContactCreatedEvent",
    "ContactDeletedEvent",
    "ContactUpdatedEvent",
    "DEFAULT_TOLERANCE",
    "DelayReport",
    "DeliveryReport",
    "DomainCreatedEvent",
    "DomainDeletedEvent",
    "DomainUpdatedEvent",
    "EmailBouncedData",
    "EmailBouncedEvent",
    "EmailClickedData",
    "EmailClickedEvent",
    "EmailComplainedData",
    "EmailComplainedEvent",
    "EmailDeliveredData",
    "EmailDeliveredEvent",
    "EmailDeliveryDelayedData",
    "EmailDeliveryDelayedEvent",
    "EmailEventData",
    "EmailFailedData",
    "EmailFailedEvent",
    "EmailOpenedData",
    "EmailOpenedEvent",
    "EmailReceivedData",
    "EmailReceivedEvent",
    "EmailScheduledData",
    "EmailScheduledEvent",
    "EmailSentEvent",
    "EmailSuppressedData",
    "EmailSuppressedEvent",
    "FailureReport",
    "InboundAttachment",
    "OpenReport",
    "UnknownWebhookEvent",
    "WEBHOOK_EVENT_TYPES",
    "WebhookEvent",
    "WebhookEventType",
    "WebhookHeaders",
    "WebhookVerificationError",
    "WebhookVerificationReason",
    "parse_event",
    "sign",
    "verify",
]

DEFAULT_TOLERANCE = 300
"""Seconds a webhook's timestamp may differ from now (5 minutes, both ways)."""

WebhookVerificationReason = Literal[
    "missing_headers",
    "invalid_timestamp",
    "timestamp_too_old",
    "timestamp_too_new",
    "invalid_secret",
    "invalid_signature",
    "invalid_payload",
]

WebhookHeaders = Union[Mapping[str, Any], Iterable[tuple[Any, Any]]]  # noqa: UP007 (a runtime alias)
"""The request's headers, names in any letter case: a mapping (a dict, Django ``request.headers``, Flask and werkzeug
headers, Starlette and httpx ``Headers``; values may be lists) or ``(name, value)`` pairs in any iterable, a one-shot
iterator included (ASGI's ``scope["headers"]``, bytes and all). The headers are read once. Repeated ``webhook-id`` or
``webhook-timestamp`` headers are rejected; all ``webhook-signature`` values are tried (space- or comma-separated)."""

_DIGITS = re.compile(r"[0-9]+")
_COALESCED_SIG = re.compile(r"([A-Za-z0-9]+,[^\s,]+)\s*,\s*(?=[A-Za-z0-9]+,)")


class WebhookVerificationError(Exception):
    """A webhook did not verify; ``reason`` says why. Answer the request with a 400 and do not trust it."""

    reason: WebhookVerificationReason

    def __init__(self, reason: WebhookVerificationReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _now() -> float:
    return time.time()


def _text(value: Any) -> str:
    return value.decode("latin-1") if isinstance(value, (bytes, bytearray)) else str(value)


def _read_headers(headers: WebhookHeaders) -> dict[str, list[str]]:
    """Every header by lowercase name, with all its values in order; the input is iterated once."""
    pairs: Any
    multi_items = getattr(headers, "multi_items", None)  # httpx and Starlette: repeated headers kept apart
    items = getattr(headers, "items", None)
    if callable(multi_items):
        pairs = multi_items()
    elif isinstance(headers, Mapping) or callable(items):
        pairs = items() if callable(items) else headers.items()  # type: ignore[union-attr]
    else:
        pairs = headers
    found: dict[str, list[str]] = {}
    for name, value in pairs:
        values = value if isinstance(value, (list, tuple)) else [value]
        found.setdefault(_text(name).lower(), []).extend(_text(v) for v in values)
    return found


def _secret_bytes(secret: str) -> bytes:
    raw = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if not key:
        raise WebhookVerificationError(
            "invalid_secret", "The signing secret is not a whsec_ secret (base64 after the prefix)."
        )
    return key


def _payload_bytes(payload: str | bytes | bytearray | memoryview) -> bytes:
    return payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)


def _signature(key: bytes, id: str, timestamp: str, payload: bytes) -> bytes:
    return hmac.new(key, f"{id}.{timestamp}.".encode() + payload, hashlib.sha256).digest()


def sign(*, id: str, timestamp: int, payload: str | bytes, secret: str) -> str:
    """The ``webhook-signature`` value (``v1,<base64>``) for a payload: for your tests, or to sign your own events."""
    digest = _signature(_secret_bytes(secret), id, str(timestamp), _payload_bytes(payload))
    return "v1," + base64.b64encode(digest).decode("ascii")


def verify(
    payload: str | bytes | bytearray | memoryview,
    headers: WebhookHeaders,
    secret: str,
    *,
    tolerance: int = DEFAULT_TOLERANCE,
) -> WebhookEvent:
    """Verify a webhook request and return its typed event.

    ``payload`` is the raw request body, exactly as received (do not parse and re-serialize it). Several signatures
    (during a secret rotation) are accepted when one matches; signatures are compared in constant time. Raises
    :class:`WebhookVerificationError` when the headers are missing, the timestamp is more than ``tolerance``
    seconds away from now, no ``v1`` signature matches, or the body is not an event.
    """
    found = _read_headers(headers)
    ids = found.get("webhook-id", [])
    timestamps = found.get("webhook-timestamp", [])
    signature = " ".join(found.get("webhook-signature", [])).strip() or None
    if not ids or not timestamps or not signature:
        raise WebhookVerificationError(
            "missing_headers", "webhook-id, webhook-timestamp and webhook-signature are required."
        )
    if len(ids) > 1:
        raise WebhookVerificationError("invalid_signature", "webhook-id must not appear more than once.")
    if len(timestamps) > 1:
        raise WebhookVerificationError("invalid_timestamp", "webhook-timestamp must not appear more than once.")
    id = ids[0]
    timestamp = timestamps[0]
    if not id or not timestamp:
        raise WebhookVerificationError(
            "missing_headers", "webhook-id, webhook-timestamp and webhook-signature are required."
        )
    if any(ch == "," or ch.isspace() for ch in id):
        raise WebhookVerificationError("invalid_signature", "webhook-id must not appear more than once.")
    if not _DIGITS.fullmatch(timestamp):
        raise WebhookVerificationError("invalid_timestamp", "webhook-timestamp is not Unix seconds.")
    age = int(_now()) - int(timestamp)
    if age > tolerance:
        raise WebhookVerificationError(
            "timestamp_too_old", f"The webhook is {age} s old; the tolerance is {tolerance} s."
        )
    if -age > tolerance:
        raise WebhookVerificationError(
            "timestamp_too_new", f"The webhook is {-age} s in the future; the tolerance is {tolerance} s."
        )

    body = _payload_bytes(payload)
    expected = _signature(_secret_bytes(secret), id, timestamp, body)
    matched = False
    for entry in _COALESCED_SIG.sub(r"\1 ", signature).split():
        version, _, value = entry.partition(",")
        if version != "v1" or not value:
            continue
        try:
            candidate = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            continue
        if hmac.compare_digest(candidate, expected):
            matched = True
    if not matched:
        raise WebhookVerificationError("invalid_signature", "No v1 signature in webhook-signature matches the payload.")

    try:
        event = json.loads(body)
    except ValueError:
        raise WebhookVerificationError("invalid_payload", "The payload is not JSON.") from None
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise WebhookVerificationError("invalid_payload", "The payload is not an event ({type, created_at, data}).")
    return parse_event(event)
