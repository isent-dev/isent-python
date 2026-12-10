"""The events isent delivers to webhook endpoints, typed per ``type`` (the spec's ``webhooks``)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Union

from ._model import Model, wire
from ._models import Contact, Domain, EmailTag

__all__ = [
    "WEBHOOK_EVENT_TYPES",
    "BounceReport",
    "ClickReport",
    "ComplaintReport",
    "ContactCreatedEvent",
    "ContactDeletedEvent",
    "ContactUpdatedEvent",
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
    "WebhookEvent",
    "WebhookEventType",
    "parse_event",
]

WebhookEventType = Literal[
    "email.sent",
    "email.delivered",
    "email.delivery_delayed",
    "email.bounced",
    "email.complained",
    "email.opened",
    "email.clicked",
    "email.suppressed",
    "email.received",
    "email.scheduled",
    "email.failed",
    "domain.created",
    "domain.updated",
    "domain.deleted",
    "contact.created",
    "contact.updated",
    "contact.deleted",
]


# Delivery reports: the ``event`` of email events, as the mail transport sent it (camelCase on the wire).


@dataclass(kw_only=True)
class BounceReport(Model):
    bounce_type: str | None = wire("bounceType", default=None)
    """For example Permanent or Transient."""
    bounce_sub_type: str | None = wire("bounceSubType", default=None)
    """For example General or NoEmail."""
    recipients: list[str] | None = None
    """The recipients this report is about."""
    diagnostic: str | None = None
    """The receiving server's answer, such as ``550 5.1.1 user unknown``."""


@dataclass(kw_only=True)
class DeliveryReport(Model):
    smtp_response: str | None = wire("smtpResponse", default=None)
    recipients: list[str] | None = None


@dataclass(kw_only=True)
class DelayReport(BounceReport):
    """A delay, or a soft (transient) bounce: those arrive as ``email.delivery_delayed``, never ``email.bounced``."""

    delay_type: str | None = wire("delayType", default=None)
    expires_at: str | None = wire("expiresAt", default=None)
    """When delivery stops being retried."""


@dataclass(kw_only=True)
class ComplaintReport(Model):
    recipients: list[str] | None = None
    feedback_type: str | None = wire("feedbackType", default=None)


@dataclass(kw_only=True)
class OpenReport(Model):
    user_agent: str | None = wire("userAgent", default=None)
    ip_address: str | None = wire("ipAddress", default=None)


@dataclass(kw_only=True)
class ClickReport(OpenReport):
    link: str | None = None


@dataclass(kw_only=True)
class FailureReport(Model):
    reason: str | None = None


# Event data


@dataclass(kw_only=True)
class EmailEventData(Model):
    """What every ``email.*`` event but ``email.received`` carries."""

    email_id: str
    from_: str
    to: list[str]
    subject: str
    tags: list[EmailTag]
    broadcast_id: str | None
    created_at: str
    """When the email was created."""


@dataclass(kw_only=True)
class EmailDeliveredData(EmailEventData):
    event: DeliveryReport


@dataclass(kw_only=True)
class EmailDeliveryDelayedData(EmailEventData):
    event: DelayReport


@dataclass(kw_only=True)
class EmailBouncedData(EmailEventData):
    """Always a permanent bounce; the address is suppressed."""

    event: BounceReport


@dataclass(kw_only=True)
class EmailComplainedData(EmailEventData):
    event: ComplaintReport


@dataclass(kw_only=True)
class EmailOpenedData(EmailEventData):
    event: OpenReport


@dataclass(kw_only=True)
class EmailClickedData(EmailEventData):
    event: ClickReport


@dataclass(kw_only=True)
class EmailSuppressedData(EmailEventData):
    recipients: list[str]
    """Recipients left out because they are on the suppression list."""


@dataclass(kw_only=True)
class EmailScheduledData(EmailEventData):
    scheduled_at: str


@dataclass(kw_only=True)
class EmailFailedData(EmailEventData):
    reason: str | None = None
    event: FailureReport | None = None


@dataclass(kw_only=True)
class InboundAttachment(Model):
    filename: str
    content_type: str
    """The MIME type."""
    size: int
    """Bytes."""


@dataclass(kw_only=True)
class EmailReceivedData(Model):
    email_id: str
    """The stored inbound email."""
    inbox_id: str | None
    """The inbox it was filed in, if any."""
    thread_id: str | None
    from_: str
    to: list[str]
    cc: list[str]
    subject: str
    message_id: str | None
    """The Message-ID header."""
    attachments: list[InboundAttachment]
    created_at: str
    """When isent received it."""


# Events


@dataclass(kw_only=True)
class EmailSentEvent(Model):
    type: Literal["email.sent"]
    created_at: str
    data: EmailEventData


@dataclass(kw_only=True)
class EmailDeliveredEvent(Model):
    type: Literal["email.delivered"]
    created_at: str
    data: EmailDeliveredData


@dataclass(kw_only=True)
class EmailDeliveryDelayedEvent(Model):
    type: Literal["email.delivery_delayed"]
    created_at: str
    data: EmailDeliveryDelayedData


@dataclass(kw_only=True)
class EmailBouncedEvent(Model):
    type: Literal["email.bounced"]
    created_at: str
    data: EmailBouncedData


@dataclass(kw_only=True)
class EmailComplainedEvent(Model):
    type: Literal["email.complained"]
    created_at: str
    data: EmailComplainedData


@dataclass(kw_only=True)
class EmailOpenedEvent(Model):
    type: Literal["email.opened"]
    created_at: str
    data: EmailOpenedData


@dataclass(kw_only=True)
class EmailClickedEvent(Model):
    type: Literal["email.clicked"]
    created_at: str
    data: EmailClickedData


@dataclass(kw_only=True)
class EmailSuppressedEvent(Model):
    type: Literal["email.suppressed"]
    created_at: str
    data: EmailSuppressedData


@dataclass(kw_only=True)
class EmailReceivedEvent(Model):
    type: Literal["email.received"]
    created_at: str
    data: EmailReceivedData


@dataclass(kw_only=True)
class EmailScheduledEvent(Model):
    type: Literal["email.scheduled"]
    created_at: str
    data: EmailScheduledData


@dataclass(kw_only=True)
class EmailFailedEvent(Model):
    type: Literal["email.failed"]
    created_at: str
    data: EmailFailedData


@dataclass(kw_only=True)
class DomainCreatedEvent(Model):
    type: Literal["domain.created"]
    created_at: str
    data: Domain


@dataclass(kw_only=True)
class DomainUpdatedEvent(Model):
    type: Literal["domain.updated"]
    created_at: str
    data: Domain


@dataclass(kw_only=True)
class DomainDeletedEvent(Model):
    type: Literal["domain.deleted"]
    created_at: str
    data: Domain


@dataclass(kw_only=True)
class ContactCreatedEvent(Model):
    type: Literal["contact.created"]
    created_at: str
    data: Contact


@dataclass(kw_only=True)
class ContactUpdatedEvent(Model):
    type: Literal["contact.updated"]
    created_at: str
    data: Contact


@dataclass(kw_only=True)
class ContactDeletedEvent(Model):
    type: Literal["contact.deleted"]
    created_at: str
    data: Contact


@dataclass(kw_only=True)
class UnknownWebhookEvent(Model):
    """An event type this SDK version does not know yet; ``data`` is the JSON as sent."""

    type: str
    created_at: str
    data: dict[str, Any]


WebhookEvent = Union[  # noqa: UP007 (a runtime alias, kept readable on Python 3.10)
    EmailSentEvent,
    EmailDeliveredEvent,
    EmailDeliveryDelayedEvent,
    EmailBouncedEvent,
    EmailComplainedEvent,
    EmailOpenedEvent,
    EmailClickedEvent,
    EmailSuppressedEvent,
    EmailReceivedEvent,
    EmailScheduledEvent,
    EmailFailedEvent,
    DomainCreatedEvent,
    DomainUpdatedEvent,
    DomainDeletedEvent,
    ContactCreatedEvent,
    ContactUpdatedEvent,
    ContactDeletedEvent,
    UnknownWebhookEvent,
]
"""One delivered event. Narrow it with ``isinstance`` or ``match`` (on the class, or on ``event.type``)."""

_EVENT_CLASSES: dict[str, type[Model]] = {
    "email.sent": EmailSentEvent,
    "email.delivered": EmailDeliveredEvent,
    "email.delivery_delayed": EmailDeliveryDelayedEvent,
    "email.bounced": EmailBouncedEvent,
    "email.complained": EmailComplainedEvent,
    "email.opened": EmailOpenedEvent,
    "email.clicked": EmailClickedEvent,
    "email.suppressed": EmailSuppressedEvent,
    "email.received": EmailReceivedEvent,
    "email.scheduled": EmailScheduledEvent,
    "email.failed": EmailFailedEvent,
    "domain.created": DomainCreatedEvent,
    "domain.updated": DomainUpdatedEvent,
    "domain.deleted": DomainDeletedEvent,
    "contact.created": ContactCreatedEvent,
    "contact.updated": ContactUpdatedEvent,
    "contact.deleted": ContactDeletedEvent,
}

WEBHOOK_EVENT_TYPES: tuple[str, ...] = tuple(_EVENT_CLASSES)
"""Every event type isent sends (17)."""


def parse_event(payload: Mapping[str, Any]) -> WebhookEvent:
    """The typed event for a parsed payload ``{type, created_at, data}`` (no signature check: use ``verify``)."""
    cls = _EVENT_CLASSES.get(str(payload.get("type")), UnknownWebhookEvent)
    return cls.from_dict(payload)  # type: ignore[return-value]
