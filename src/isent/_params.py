"""Request parameters that are objects or lists of objects: plain dicts, typed with TypedDicts."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import IO, Literal, TypedDict, Union

__all__ = [
    "AttachmentParam",
    "BatchEmailParams",
    "EmailTagParam",
    "RequestOptions",
    "TemplateParam",
    "TemplateVariableParam",
    "TopicSubscriptionParam",
]

Recipients = Union[str, Iterable[str]]  # noqa: UP007 (a runtime alias, kept readable on Python 3.10)
"""One address, or a list of up to 50."""

TemplateVariableValue = Union[str, int, float, bool, None]  # noqa: UP007


class RequestOptions(TypedDict, total=False):
    """Per-call options, the ``request_options`` argument of every method."""

    timeout: float
    """Seconds per attempt (each of connect, read, write and pool); overrides the client's ``timeout``."""
    max_retries: int
    """Overrides the client's ``max_retries`` for this call."""
    headers: Mapping[str, str]
    """Extra request headers for this call."""


class EmailTagParam(TypedDict):
    name: str
    value: str


class _TemplateRequired(TypedDict):
    id: str
    """The template's id or alias. It must be published."""


class TemplateParam(_TemplateRequired, total=False):
    variables: Mapping[str, TemplateVariableValue]
    """Values for the template's variables, keys exactly as the template names them."""


class AttachmentParam(TypedDict, total=False):
    """An attachment: exactly one of ``content``, ``path`` and ``url``.

    ``content`` is base64 text (sent as is), bytes, or a binary file object (read when you send). ``path`` is read
    from disk and ``url`` downloaded when you send, with the call's timeout. ``filename`` defaults to the file's or
    URL's last segment; ``content_type`` to the download's ``content-type``, else the API guesses it from the
    filename's extension. Attachments total at most 3 MB per email. Use ``Attachment.from_url(...)`` (or the other
    ``Attachment.from_*`` builders) when attachment values may be inspected or logged: caller-owned plain ``dict``
    literals and serialized wire JSON payloads retain their literal fields.
    """

    filename: str
    content: str | bytes | bytearray | memoryview | IO[bytes]
    path: str | os.PathLike[str]
    url: str
    content_type: str
    content_id: str
    """Unique inline ID for this message, without angle brackets or the ``cid:`` prefix."""


class TopicSubscriptionParam(TypedDict):
    id: str
    subscribed: bool


class _TemplateVariableRequired(TypedDict):
    key: str
    type: Literal["string", "number", "url", "date"]


class TemplateVariableParam(_TemplateVariableRequired, total=False):
    fallback: str
    required: bool
    """``True``: sends fail unless they pass it. ``False``: optional (empty without a fallback)."""


BatchEmailParams = TypedDict(
    "BatchEmailParams",
    {
        "from": str,
        "to": Recipients,
        "cc": Recipients,
        "bcc": Recipients,
        "reply_to": Recipients,
        "subject": str,
        "html": str,
        "text": str,
        "tags": Iterable[EmailTagParam],
        "headers": Mapping[str, str],
        "template": TemplateParam,
    },
    total=False,
)
"""One email of ``emails.batch``: the API's names (``from``, ``reply_to``), no attachments and no scheduling.

``to`` is required, and either ``template``, or ``from``, ``subject`` and ``html`` or ``text``.
"""
