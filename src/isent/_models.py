"""Response objects, one per schema of the OpenAPI document. Timestamps are ISO 8601 strings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ._model import Model, redacted_repr, wire

__all__ = [
    "ApiKey",
    "ApiKeyCreated",
    "AttachmentDownload",
    "AutomationRun",
    "Broadcast",
    "Contact",
    "ContactTopic",
    "DeletedObject",
    "DeletedSuppression",
    "DnsRecord",
    "Domain",
    "Email",
    "EmailAttachment",
    "EmailDetail",
    "EmailEvent",
    "EmailTag",
    "EventAccepted",
    "ReceivedEmail",
    "ReceivedEmailAttachment",
    "ReceivedEmailDetail",
    "SandboxEmail",
    "SandboxEmailEvent",
    "SandboxEmailPreview",
    "SandboxEventType",
    "Segment",
    "SegmentContactRemoved",
    "SegmentContactsAdded",
    "SendBatchResponse",
    "SendEmailResponse",
    "Suppression",
    "Template",
    "TemplateVariable",
    "Topic",
    "Webhook",
    "WebhookDelivery",
    "WebhookWithSecret",
]

EmailStatus = Literal[
    "queued",
    "scheduled",
    "sent",
    "delivered",
    "delivery_delayed",
    "opened",
    "clicked",
    "bounced",
    "complained",
    "suppressed",
    "failed",
    "canceled",
]
DomainStatus = Literal["not_started", "pending", "verified", "temporary_failure", "failed"]


# Emails


@dataclass(kw_only=True)
class EmailTag(Model):
    name: str
    value: str


@dataclass(kw_only=True)
class EmailAttachment(Model):
    """An attachment's metadata (the content is not returned)."""

    filename: str
    content_type: str = wire("contentType")
    """The MIME type."""
    size: int
    """Bytes."""
    content_id: str | None = None
    """Inline Content-ID if supplied on send."""

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        # Keep the original wire shape when constructing ordinary attachments by hand.
        if not hasattr(self, "_raw") and self.content_id is None:
            del data["content_id"]
        return data


@dataclass(kw_only=True)
class Email(Model):
    """An email without its content (lists, reschedule and cancel)."""

    object: Literal["email"]
    id: str
    from_: str
    to: list[str]
    cc: list[str]
    bcc: list[str]
    reply_to: list[str]
    subject: str
    tags: list[EmailTag]
    attachments: list[EmailAttachment]
    status: EmailStatus
    last_event: EmailStatus
    """The latest delivery event; the same as ``status``."""
    broadcast_id: str | None
    template_id: str | None
    created_at: str
    scheduled_at: str | None
    sent_at: str | None
    error: str | None
    """Why the email failed or was not sent."""


@dataclass(kw_only=True)
class EmailEvent(Model):
    """A delivery event of an email."""

    type: Literal[
        "scheduled",
        "sent",
        "delivered",
        "delivery_delayed",
        "opened",
        "clicked",
        "bounced",
        "complained",
        "suppressed",
        "failed",
        "received",
        "canceled",
    ]
    occurred_at: str
    data: dict[str, Any]
    """Event details (bounce type and diagnostic, clicked link ...), with keys as the mail transport reports them."""


@dataclass(kw_only=True)
class EmailDetail(Email):
    """An email with its content and delivery events (oldest first)."""

    html: str | None
    text: str | None
    events: list[EmailEvent]


@dataclass(kw_only=True)
class SendEmailResponse(Model):
    id: str


@dataclass(kw_only=True)
class SendBatchResponse(Model):
    data: list[SendEmailResponse]
    """One id per email, in request order."""


SandboxEventType = Literal["email.delivered", "email.bounced", "email.complained", "email.received"]


@dataclass(kw_only=True)
class SandboxEmailPreview(Model):
    subject: str
    html: str | None = field(repr=False)
    text: str | None = field(repr=False)


@dataclass(kw_only=True)
class SandboxEmailEvent(Model):
    type: SandboxEventType
    created_at: str
    data: dict[str, Any]


@dataclass(kw_only=True)
class SandboxEmail(Model):
    """A temporary email ID, a rendered preview and an unsigned webhook fixture."""

    id: str
    preview: SandboxEmailPreview
    event: SandboxEmailEvent


# Received emails


@dataclass(kw_only=True)
class ReceivedEmail(Model):
    """A received email without its body."""

    object: Literal["email"]
    id: str
    direction: Literal["inbound"]
    domain_id: str | None
    from_: str
    to: list[str]
    subject: str
    envelope_recipient: str | None
    received_at: str


@dataclass(kw_only=True)
class ReceivedEmailAttachment(Model):
    """Attachment metadata. Download by id when available."""

    id: str | None
    filename: str
    content_type: str
    size: int
    content_id: str | None
    disposition: Literal["attachment", "inline"] | None
    available: bool


@dataclass(kw_only=True)
class ReceivedEmailDetail(ReceivedEmail):
    """A received email with its parsed content."""

    cc: list[str]
    reply_to: list[str]
    text: str | None = field(repr=False)
    html: str | None = field(repr=False)
    headers: dict[str, str] = field(repr=False)
    message_id: str | None
    in_reply_to: str | None
    error: str | None
    attachments: list[ReceivedEmailAttachment]


@dataclass(kw_only=True)
class AttachmentDownload(Model):
    """The attachment bytes and the HTTP metadata in ``last_response``."""

    content: bytes = field(repr=False)


# Domains


@dataclass(kw_only=True)
class DnsRecord(Model):
    record: Literal["ownership", "dkim", "spf", "dmarc", "receiving", "tracking"]
    type: Literal["TXT", "MX", "CNAME"]
    name: str
    value: str
    priority: int | None
    ttl: str
    status: DomainStatus
    required: bool


@dataclass(kw_only=True)
class Domain(Model):
    object: Literal["domain"]
    id: str
    name: str
    status: DomainStatus
    region: str
    sending: bool
    receiving: bool
    dns_provider: str | None
    open_tracking: bool
    click_tracking: bool
    tls: Literal["opportunistic", "enforced"]
    tracking_subdomain: str | None
    return_path: str
    ip_pool: Literal["shared", "dedicated"]
    dedicated_ip_id: str | None
    created_at: str
    last_checked_at: str | None
    verified_at: str | None
    records: list[DnsRecord] | None = None
    """The DNS records to publish; not included in lists."""


# API keys


@dataclass(kw_only=True)
class ApiKey(Model):
    object: Literal["api_key"]
    id: str
    name: str
    token_prefix: str
    permission: Literal["full_access", "sending_access"]
    domain_id: str | None
    last_used_at: str | None
    created_at: str
    expires_at: str | None
    """When the key stops working; ``None`` when it never does. Keys from ``isent login --web`` expire, and a key
    created with an expiring key expires with it."""
    parent_key_id: str | None
    """The API key this key was created with; ``None`` when a person created it (in the dashboard or with
    ``isent login --web``). Revoking that key revokes this one too."""


@dataclass(kw_only=True)
class ApiKeyCreated(ApiKey):
    token: str
    """The key itself, returned only once: store it now. ``repr()`` and ``str()`` show it as ``[redacted]``."""

    def __repr__(self) -> str:
        return redacted_repr(self, "token")


# Audience


@dataclass(kw_only=True)
class Contact(Model):
    object: Literal["contact"]
    id: str
    email: str
    first_name: str | None
    last_name: str | None
    unsubscribed: bool
    properties: dict[str, str | int | float | bool | None]
    """Your custom properties, keys exactly as you set them."""
    created_at: str
    updated_at: str


@dataclass(kw_only=True)
class ContactTopic(Model):
    """A contact's subscription to one topic."""

    id: str
    name: str
    subscribed: bool


@dataclass(kw_only=True)
class Segment(Model):
    object: Literal["segment"]
    id: str
    name: str
    filter: dict[str, Any] | None
    contacts_count: int
    created_at: str


@dataclass(kw_only=True)
class SegmentContactsAdded(Model):
    object: Literal["segment"]
    id: str
    added: int
    contacts_count: int


@dataclass(kw_only=True)
class SegmentContactRemoved(Model):
    object: Literal["segment"]
    id: str
    contacts_count: int


@dataclass(kw_only=True)
class Topic(Model):
    object: Literal["topic"]
    id: str
    name: str
    description: str | None
    default_subscription: Literal["opt_in", "opt_out"]
    visibility: Literal["public", "private"]
    created_at: str


@dataclass(kw_only=True)
class Suppression(Model):
    object: Literal["suppression"]
    id: str
    email: str
    reason: Literal["bounce", "complaint", "unsubscribe", "manual"]
    source_email_id: str | None
    detail: str | None
    created_at: str


@dataclass(kw_only=True)
class DeletedSuppression(Model):
    object: Literal["suppression"]
    id: str
    email: str
    deleted: bool


# Marketing


@dataclass(kw_only=True)
class Broadcast(Model):
    object: Literal["broadcast"]
    id: str
    name: str
    segment_id: str | None
    topic_id: str | None
    template_id: str | None
    from_: str | None
    reply_to: str | None
    subject: str
    preview_text: str | None
    html: str | None
    text: str | None
    status: Literal["draft", "scheduled", "held", "sending", "sent", "canceled"]
    recipient_count: int | None
    scheduled_at: str | None
    sent_at: str | None
    created_at: str


@dataclass(kw_only=True)
class TemplateVariable(Model):
    key: str
    type: Literal["string", "number", "url", "date"]
    fallback: str | None = None
    required: bool | None = None
    """``True``: a send fails unless it passes this variable (the fallback is not used). ``False``: optional, empty
    when neither a value nor a fallback is given. ``None`` (left out): the fallback, else the send fails."""


@dataclass(kw_only=True)
class Template(Model):
    object: Literal["template"]
    id: str
    name: str
    alias: str | None
    subject: str
    preview_text: str | None
    """The preheader inbox lists show after the subject. Sends add it to the top of the html, hidden."""
    editor: Literal["visual", "html"]
    """``visual``: built in the dashboard's visual editor, which renders html and text. ``html``: html written by
    hand. Setting ``html`` through the API makes a template ``html``."""
    from_: str | None
    reply_to: str | None
    html: str
    text: str | None
    variables: list[TemplateVariable]
    status: Literal["draft", "published"]
    published_version: int | None
    created_at: str
    updated_at: str


@dataclass(kw_only=True)
class AutomationRun(Model):
    object: Literal["automation_run"]
    id: str
    automation_id: str
    status: Literal["running", "waiting", "completed", "failed", "canceled", "exited"]


@dataclass(kw_only=True)
class EventAccepted(Model):
    object: Literal["event"]
    event: str
    contact_id: str
    runs: list[AutomationRun]
    """The automation runs the event started."""
    limit_reached: bool | None = None
    """True when the monthly allowance blocked additional matching runs."""


# Webhooks


@dataclass(kw_only=True)
class Webhook(Model):
    object: Literal["webhook"]
    id: str
    url: str
    description: str | None
    events: list[str]
    status: Literal["enabled", "disabled"]
    failing_since: str | None
    created_at: str


@dataclass(kw_only=True)
class WebhookWithSecret(Webhook):
    signing_secret: str
    """The ``whsec_`` secret to verify deliveries with, returned only here. ``repr()`` and ``str()`` show it as
    ``[redacted]``."""

    def __repr__(self) -> str:
        return redacted_repr(self, "signing_secret")


@dataclass(kw_only=True)
class WebhookDelivery(Model):
    object: Literal["webhook_delivery"]
    id: str
    webhook_id: str
    event_id: str
    event_type: str
    status: Literal["pending", "retrying", "succeeded", "failed"]
    attempt: int
    response_status: int | None
    response_body: str | None
    duration_ms: int | None
    next_attempt_at: str | None
    last_attempt_at: str | None
    created_at: str
    payload: dict[str, Any]
    """The event as delivered (``{type, created_at, data}``)."""


@dataclass(kw_only=True)
class DeletedObject(Model):
    """What a delete answers."""

    object: Literal["domain", "api_key", "contact", "segment", "topic", "broadcast", "template", "webhook"]
    id: str
    deleted: bool
