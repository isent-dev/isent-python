"""A Django email backend that sends through isent.

    # settings.py, Django 6.1 and later
    MAILERS = {"default": {"BACKEND": "isent.django.EmailBackend"}}
    # earlier Django
    EMAIL_BACKEND = "isent.django.EmailBackend"

    ISENT_API_KEY = env("ISENT_API_KEY")  # optional: the ISENT_API_KEY environment variable works too

The key and base URL can also be ``OPTIONS`` of the mailer (``{"api_key": ..., "base_url": ...}``). Then
``send_mail``, ``EmailMessage`` and ``EmailMultiAlternatives`` send with isent: text and HTML bodies, cc, bcc,
reply-to, extra headers and attachments. Set ``message.isent`` to a dict of extra ``emails.send`` arguments
(``tags``, ``scheduled_at``, ``template``, ``headers``, ``idempotency_key``). After sending, ``message.isent_id`` is
the email's id.

Needs the ``django`` extra: ``pip install "isent[django]"``.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from email.message import Message
from typing import Any

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.message import EmailMessage

from ._errors import IsentError
from ._params import AttachmentParam
from ._sync.client import Isent

__all__ = ["EmailBackend"]

_EXTRA_ARGUMENTS = frozenset({"tags", "scheduled_at", "template", "headers", "idempotency_key"})
_RESERVED_HEADERS = frozenset(
    {
        "from",
        "sender",
        "to",
        "cc",
        "bcc",
        "reply-to",
        "subject",
        "date",
        "message-id",
        "content-type",
        "content-transfer-encoding",
        "mime-version",
        "return-path",
        "dkim-signature",
    }
)
_RESERVED_HEADER_PREFIXES = ("resent-", "x-ses-")


def _is_reserved_header(name: str) -> bool:
    lower = name.lower()
    return lower in _RESERVED_HEADERS or lower.startswith(_RESERVED_HEADER_PREFIXES)


class EmailBackend(BaseEmailBackend):
    """Sends each message with ``emails.send`` (with an idempotency key, so retries never send twice).

    Options, all optional: ``api_key`` (default: the ``ISENT_API_KEY`` setting, then the environment variable),
    ``base_url`` (default: the ``ISENT_BASE_URL`` setting) and ``client``, an :class:`isent.Isent` to send with.
    """

    def __init__(
        self,
        fail_silently: bool = False,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        client: Isent | None = None,
        **kwargs: Any,
    ) -> None:
        # fail_silently is ours to keep: Django 6.1 no longer takes it in BaseEmailBackend.
        super().__init__(**kwargs)
        self.fail_silently = fail_silently
        self.api_key = api_key or getattr(settings, "ISENT_API_KEY", None)
        self.base_url = base_url or getattr(settings, "ISENT_BASE_URL", None)
        self._client = client
        self._owns_client = client is None

    def open(self) -> bool:
        """Create the client; True when this call created it."""
        if self._client is not None:
            return False
        try:
            self._client = Isent(self.api_key, base_url=self.base_url)
        except IsentError:
            if not self.fail_silently:
                raise
            return False
        return True

    def close(self) -> None:
        if self._client is not None and self._owns_client:
            self._client.close()
            self._client = None

    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        """Send every message; answers how many were sent."""
        if not email_messages:
            return 0
        created = self.open()
        if self._client is None:
            return 0
        try:
            sent = 0
            for message in email_messages:
                if not message.recipients():
                    continue
                try:
                    message.isent_id = self._client.emails.send(**_arguments(message)).id  # type: ignore[attr-defined]
                except (IsentError, ValueError):
                    if not self.fail_silently:
                        raise
                    continue
                sent += 1
            return sent
        finally:
            if created:
                self.close()


def _arguments(message: EmailMessage) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "from_": message.from_email,
        "to": list(message.to),
        "subject": message.subject,
    }
    if message.cc:
        arguments["cc"] = list(message.cc)
    if message.bcc:
        arguments["bcc"] = list(message.bcc)
    if message.reply_to:
        arguments["reply_to"] = list(message.reply_to)
    body_key = "html" if message.content_subtype == "html" else "text"
    if message.body:
        arguments[body_key] = message.body
    for content, mimetype in getattr(message, "alternatives", None) or []:
        if mimetype != "text/html" or "html" in arguments:
            raise ValueError(f"isent sends one text and one HTML body; this message also has {mimetype}.")
        arguments["html"] = content.decode() if isinstance(content, bytes) else content
    if message.extra_headers:
        headers = {str(k): str(v) for k, v in message.extra_headers.items() if not _is_reserved_header(str(k))}
        if headers:
            arguments["headers"] = headers
    attachments = [_attachment(item) for item in message.attachments]
    if attachments:
        arguments["attachments"] = attachments
    extra = getattr(message, "isent", None) or {}
    unknown = set(extra) - _EXTRA_ARGUMENTS
    if unknown:
        raise ValueError(f"message.isent takes {sorted(_EXTRA_ARGUMENTS)}, not {sorted(unknown)}.")
    if "headers" in extra:
        arguments["headers"] = {**arguments.get("headers", {}), **extra["headers"]}
    arguments.update({k: v for k, v in extra.items() if k != "headers"})
    if "text" not in arguments and "html" not in arguments and "template" not in arguments:
        # An empty body (an attachment-only message, say) is still an email: the API needs text, html or a template.
        arguments["text"] = ""
    return arguments


def _attachment(item: Any) -> AttachmentParam:
    """A Django attachment: a MIME part, or a (filename, content, mimetype) tuple."""
    if isinstance(item, Message):
        filename = item.get_filename()
        content = _part_bytes(item, filename)
        mimetype = item.get_content_type()
    else:
        filename, raw, mimetype = item
        content = raw.encode() if isinstance(raw, str) else bytes(raw)
    if not filename:
        raise ValueError("isent needs a filename for every attachment (inline parts without one are not supported).")
    attachment: AttachmentParam = {"filename": filename, "content": base64.b64encode(content).decode("ascii")}
    if mimetype:
        attachment["content_type"] = mimetype
    if isinstance(item, Message) and item.get_content_disposition() != "attachment" and "Content-ID" in item:
        # MIME wraps a Content-ID in angle brackets. The send API takes its bare value.
        cid = str(item["Content-ID"]).strip()
        attachment["content_id"] = cid[1:-1] if cid.startswith("<") and cid.endswith(">") else cid
    return attachment


def _part_bytes(part: Message, filename: str | None) -> bytes:
    """The bytes of an attached MIME part, as a mail client would save them."""
    name = filename or "an attachment"
    if part.get_content_maintype() == "message":
        # A forwarded email (message/rfc822): the attached message itself, as an .eml file holds it. Other message/*
        # types (a delivery status, say): the part's body as it is written out.
        inner = part.get_payload()
        if isinstance(inner, list) and len(inner) == 1 and isinstance(inner[0], Message):
            return inner[0].as_bytes()
        entity = part.as_bytes()
        separator = (part.policy.linesep * 2).encode("ascii")
        if separator not in entity:
            raise ValueError(f"isent cannot send {name}: its {part.get_content_type()} body could not be written out.")
        return entity.split(separator, 1)[1]
    if part.is_multipart():
        # The whole MIME entity, so its boundary (in its own Content-Type header) stays with the parts.
        return part.as_bytes()
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        raise ValueError(f"isent cannot read the content of {name} ({part.get_content_type()}).")
    return payload
