from __future__ import annotations

import base64
import os
import posixpath
from collections.abc import Mapping
from typing import IO, Any, cast
from urllib.parse import unquote, urljoin, urlsplit

from ._errors import IsentError
from ._params import AttachmentParam

__all__ = [
    "MAX_ATTACHMENT_BYTES",
    "MAX_REDIRECTS",
    "Attachment",
    "check_declared_length",
    "check_size",
    "downloaded",
    "encode_local",
    "is_url",
    "parse_url",
    "redirect_target",
    "shown_url",
    "too_large",
    "url_filename",
]

MAX_ATTACHMENT_BYTES = 3 * 1024 * 1024
"""The API's limit for an email's attachments (3 MB): a download stops past it."""
MAX_REDIRECTS = 10
"""Redirects a download follows, each to http or https only."""


def _invalid(message: str) -> IsentError:
    return IsentError("invalid_attachment", message)


def _b64(data: bytes | bytearray | memoryview) -> str:
    return base64.b64encode(bytes(data)).decode("ascii")


def _basename(path: str) -> str:
    return os.path.basename(path.rstrip("/\\")) or ""


def _read_path(path: str | os.PathLike[str]) -> bytes:
    try:
        with open(path, "rb") as file:
            return file.read()
    except OSError as exc:
        raise _invalid(f"Could not read the attachment {os.fspath(path)}: {exc.strerror or exc}") from exc


def _read_stream(stream: IO[bytes]) -> bytes:
    try:
        data: Any = stream.read()
    except (OSError, ValueError) as exc:
        raise _invalid(f"Could not read the attachment stream: {exc}") from exc
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise _invalid("An attachment stream must give bytes: open the file in binary mode ('rb').")
    return bytes(data)


def _wire(filename: str | None, content: str, content_type: str | None, content_id: str | None) -> dict[str, str]:
    if not filename:
        raise _invalid("An attachment needs a filename.")
    encoded = {"filename": filename, "content": content}
    if content_type:
        encoded["content_type"] = content_type
    if content_id is not None:
        encoded["content_id"] = content_id
    return encoded


def _sources(attachment: Mapping[str, Any]) -> list[str]:
    if not isinstance(attachment, Mapping):
        raise _invalid("An attachment is a dict with content, path or url (see isent.Attachment).")
    sources = [key for key in ("content", "path", "url") if attachment.get(key) is not None]
    if len(sources) != 1:
        raise _invalid("An attachment needs exactly one of content, path and url.")
    return sources


def is_url(attachment: Mapping[str, Any]) -> bool:
    """True when the attachment is downloaded from a URL (which the client does with its own HTTP client)."""
    return _sources(attachment) == ["url"]


def encode_local(attachment: Mapping[str, Any]) -> dict[str, str]:
    """An attachment from content or a path, as the API takes it (base64)."""
    (source,) = _sources(attachment)
    filename = attachment.get("filename")
    content_type = attachment.get("content_type")
    content_id = attachment.get("content_id")
    if source == "path":
        path = attachment["path"]
        return _wire(filename or _basename(os.fspath(path)), _b64(_read_path(path)), content_type, content_id)
    content = attachment["content"]
    if isinstance(content, str):
        return _wire(filename, content, content_type, content_id)
    if isinstance(content, (bytes, bytearray, memoryview)):
        return _wire(filename, _b64(content), content_type, content_id)
    if hasattr(content, "read"):
        name = getattr(content, "name", None)
        default = _basename(name) if isinstance(name, str) else None
        return _wire(filename or default, _b64(_read_stream(content)), content_type, content_id)
    raise _invalid(f"Attachment content must be base64 text, bytes or a binary file, not {type(content).__name__}.")


def shown_url(url: str) -> str:
    """Format an http(s) URL as origin-only so URL credentials never enter errors."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return "<invalid-url>"
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return "<invalid-url>"
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    netloc = f"{host}:{port}" if port is not None else host
    return f"{parts.scheme.lower()}://{netloc}"


def parse_url(url: object) -> str:
    """The URL of a download, checked: absolute http or https."""
    text = str(url)
    parts = None
    try:
        candidate = urlsplit(text)
        _ = candidate.port
        parts = candidate
    except ValueError:
        parts = None
    if parts is None or parts.scheme not in ("http", "https") or not parts.netloc or parts.hostname is None:
        raise _invalid(f"The attachment URL {shown_url(text)} is not an absolute http(s) URL.")
    return text


def too_large(url: str) -> IsentError:
    return _invalid(f"The attachment {shown_url(url)} is larger than 3 MB, the API's limit for an email's attachments.")


def check_size(url: str, size: int) -> None:
    """Raise once a download (or its declared content-length) passes the API's limit."""
    if size > MAX_ATTACHMENT_BYTES:
        raise too_large(url)


def check_declared_length(url: str, declared: str) -> None:
    """Validate an optional Content-Length header using bounded ASCII-decimal parsing."""
    trimmed = declared.strip(" \t")
    if not trimmed:
        return
    if not (trimmed.isascii() and trimmed.isdigit()):
        raise _invalid(f"Could not fetch the attachment {shown_url(url)}.")
    digits = trimmed.lstrip("0") or "0"
    if len(digits) > 10 or int(digits) > MAX_ATTACHMENT_BYTES:
        raise too_large(url)


def redirect_target(url: str, current: str, status: int, location: str | None, hops: int) -> str | None:
    """Where a download's answer redirects to, checked; None when it is not a redirect.

    Only http and https are followed, never from https to http, and at most MAX_REDIRECTS times.
    """
    if not 300 <= status < 400 or location is None:
        return None
    if hops >= MAX_REDIRECTS:
        raise _invalid(f"Could not fetch the attachment {shown_url(url)}: more than {MAX_REDIRECTS} redirects.")
    parts = None
    target = ""
    try:
        candidate_target = urljoin(current, location)
        candidate_parts = urlsplit(candidate_target)
        _ = candidate_parts.port
        target = candidate_target
        parts = candidate_parts
    except ValueError:
        parts = None
    if parts is None:
        raise _invalid(f"Could not fetch the attachment {shown_url(url)}: it redirects to an invalid URL.")
    downgrade = urlsplit(current).scheme == "https" and parts.scheme == "http"
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.hostname is None or downgrade:
        where = f"{parts.scheme}:" if parts.scheme else "an invalid URL"
        raise _invalid(
            f"Could not fetch the attachment {shown_url(url)}: it redirects to {where}, which is not followed."
        )
    return target


def url_filename(url: str) -> str:
    return unquote(posixpath.basename(urlsplit(url).path.rstrip("/")))


def downloaded(attachment: Mapping[str, Any], url: str, content: bytes, response_type: str | None) -> dict[str, str]:
    content_type = attachment.get("content_type") or (response_type or "").split(";")[0].strip() or None
    given_filename = attachment.get("filename")
    derived = not given_filename
    encoded = _wire(
        given_filename if not derived else url_filename(url), _b64(content), content_type, attachment.get("content_id")
    )
    return cast(dict[str, str], _AttachmentDict(encoded, url_derived=derived))


class _AttachmentDict(dict[str, Any]):
    """SDK-owned attachment mapping whose ``repr``/``str``/``pprint`` redact signed URLs and content."""

    __slots__ = ("_url_derived",)

    def __init__(self, data: Mapping[str, Any], *, url_derived: bool = False) -> None:
        super().__init__(data)
        self._url_derived = url_derived

    def _shown(self) -> dict[str, Any]:
        if "url" in self:
            out: dict[str, Any] = {"url": shown_url(str(self["url"]))}
            if "filename" in self:
                out["filename"] = self["filename"]
        else:
            fname = "[from-url]" if self._url_derived else self.get("filename")
            raw = self.get("content", "")
            if isinstance(raw, str):
                summary = f"<{len(raw)} base64 chars>"
            elif isinstance(raw, (bytes, bytearray, memoryview)):
                summary = f"<{len(raw)} bytes>"
            else:
                summary = "<stream>"
            out = {"filename": fname, "content": summary}
        if "content_type" in self:
            out["content_type"] = self["content_type"]
        return out

    def __repr__(self) -> str:
        return f"Attachment({self._shown()!r})"

    def __str__(self) -> str:
        return self.__repr__()


class Attachment:
    """Build attachments for ``emails.send``: from a file path, bytes, a binary file object or a URL.

    Set ``content_id`` to a unique bare ID such as ``logo`` and use ``cid:logo`` in the email HTML.

    Each returns an SDK-owned ``dict`` whose ``repr()``, ``str()`` and ``pprint`` redact signed URLs (to origin
    only), URL-derived filenames (``[from-url]``) and base64 content while ``json.dumps`` preserves wire fields.
    Caller-owned plain ``dict`` literals (``{"path": ...}``, ``{"url": ...}``, ``{"content": ...}``) also work and
    keep Python's native dict repr, so use ``Attachment.from_url()`` when attachment inputs may be logged.
    """

    def __init__(self) -> None:
        raise TypeError(
            "Attachment is a namespace: use Attachment.from_path(), from_bytes(), from_file() or from_url()."
        )

    @staticmethod
    def from_path(
        path: str | os.PathLike[str],
        *,
        filename: str | None = None,
        content_type: str | None = None,
        content_id: str | None = None,
    ) -> AttachmentParam:
        """A file on disk, named after the file unless you pass ``filename``."""
        encoded = encode_local(
            {"path": path, "filename": filename, "content_type": content_type, "content_id": content_id}
        )
        return _typed(encoded)

    @staticmethod
    def from_bytes(
        content: bytes | bytearray | memoryview,
        filename: str,
        *,
        content_type: str | None = None,
        content_id: str | None = None,
    ) -> AttachmentParam:
        """Bytes in memory."""
        encoded = encode_local(
            {"content": content, "filename": filename, "content_type": content_type, "content_id": content_id}
        )
        return _typed(encoded)

    @staticmethod
    def from_file(
        file: IO[bytes], *, filename: str | None = None, content_type: str | None = None, content_id: str | None = None
    ) -> AttachmentParam:
        """A binary file object (``open(path, "rb")``, ``io.BytesIO``, an upload), read to its end now."""
        encoded = encode_local(
            {"content": file, "filename": filename, "content_type": content_type, "content_id": content_id}
        )
        return _typed(encoded)

    @staticmethod
    def from_url(
        url: str, *, filename: str | None = None, content_type: str | None = None, content_id: str | None = None
    ) -> AttachmentParam:
        """A URL downloaded when sending; ``repr()`` and ``str()`` show only its origin."""
        checked = parse_url(url)
        data: dict[str, str] = {"url": checked}
        derived = not filename
        if not derived and filename is not None:
            data["filename"] = filename
        if content_type is not None:
            data["content_type"] = content_type
        if content_id is not None:
            data["content_id"] = content_id
        return cast(AttachmentParam, _AttachmentDict(data, url_derived=derived))


def _typed(encoded: dict[str, str]) -> AttachmentParam:
    return cast(AttachmentParam, _AttachmentDict(encoded))
