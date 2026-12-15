"""What the sync and async clients share: configuration, request building, retry decisions and response parsing.

Nothing here does I/O except the two sleep functions, which tests replace.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import secrets
import time
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, Generic, Literal, TypeVar
from urllib.parse import quote, urlencode

import httpx

from ._errors import IsentError
from ._model import Model
from ._params import RequestOptions
from ._response import ResponseInfo, request_id_of
from ._version import __version__

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_TIMEOUT",
    "NOT_GIVEN",
    "ClientConfig",
    "NotGiven",
    "Prepared",
    "RequestSpec",
    "asleep",
    "backoff_delay",
    "compact",
    "encode_path",
    "parse_retry_after",
    "sleep",
    "uuid7",
]

DEFAULT_BASE_URL = "https://api.isent.dev/v1"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 2
USER_AGENT = f"isent-python/{__version__}"

# Full-jitter backoff over 0.5 s, 1 s, 2 s ... capped at 8 s. A retry-after over 60 s is not waited for.
BACKOFF_BASE = 0.5
BACKOFF_CAP = 8.0
MAX_RETRY_AFTER = 60.0

T = TypeVar("T", bound=Model)


def sleep(seconds: float) -> None:
    time.sleep(seconds)


async def asleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


class NotGiven:
    """The default of optional arguments that also accept ``None`` (which sends JSON null, to clear a field)."""

    _instance: NotGiven | None = None

    def __new__(cls) -> NotGiven:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self) -> Literal[False]:
        return False

    def __repr__(self) -> str:
        return "NOT_GIVEN"


NOT_GIVEN = NotGiven()


def env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def uuid7(now_ms: int | None = None) -> str:
    """A UUID v7 (RFC 9562): 48-bit Unix milliseconds, then random bits. The default Idempotency-Key."""
    ms = time.time_ns() // 1_000_000 if now_ms is None else now_ms
    value = bytearray(ms.to_bytes(6, "big") + secrets.token_bytes(10))
    value[6] = 0x70 | (value[6] & 0x0F)
    value[8] = 0x80 | (value[8] & 0x3F)
    h = value.hex()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def encode_path(segment: str) -> str:
    """A path parameter, percent-encoded; ``@`` and ``+`` stay readable (contacts and suppressions by address).

    Raises ValueError, before anything is sent, for an empty, ``.`` or ``..`` one.
    """
    # "." and ".." would reach another endpoint once the URL is normalised ("/emails/.." is "/").
    if not isinstance(segment, str) or segment in ("", ".", ".."):
        raise ValueError(f'A path parameter must be a non-empty string other than "." and "..", not {segment!r}.')
    return quote(segment, safe="@+")


_DELAY_SECONDS = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def parse_retry_after(value: str | None, now: float | None = None) -> float | None:
    """``retry-after`` in seconds, from delay seconds or an HTTP date (any of RFC 9110's three forms, read as GMT).

    ``None`` when absent or unreadable (``nan``, ``inf``, ``-3``, ``1e3`` ... are not delay seconds).
    """
    if value is None or not value.strip():
        return None
    text = value.strip()
    if _DELAY_SECONDS.fullmatch(text):
        return float(text)
    try:
        date = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    current = time.time() if now is None else now
    return max(0.0, date.timestamp() - current)


def backoff_delay(attempt: int, rand: Callable[[], float] | None = None) -> float:
    """Full jitter: a random wait up to 0.5 s doubled per attempt, capped at 8 s."""
    return (rand or random.random)() * min(BACKOFF_CAP, BACKOFF_BASE * float(2**attempt))


def compact(values: Mapping[str, Any], *, nullable: Sequence[str] = ()) -> dict[str, Any]:
    """A JSON body from keyword arguments: leaves out NOT_GIVEN, and None unless the field takes null."""
    body: dict[str, Any] = {}
    for key, value in values.items():
        if value is NOT_GIVEN or (value is None and key not in nullable):
            continue
        body[key] = value
    return body


def to_json(value: Any) -> Any:
    """A request value as plain JSON types, recursively.

    Any mapping (``dict``, ``UserDict``, ``MappingProxyType``, ``httpx.Headers`` ...) becomes a dict and any other
    collection (tuple, set, generator ...) a list, so every argument typed ``Mapping`` or ``Sequence`` can be sent.
    Datetimes become ISO 8601 (naive ones are taken as UTC) and dates ``YYYY-MM-DD``; enums give their value,
    decimals a number and UUIDs their text. Keys are kept exactly as given.
    """
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, Enum):
        return to_json(value.value)
    if isinstance(value, Mapping):
        return {to_json(key) if isinstance(key, Enum) else key: to_json(item) for key, item in value.items()}
    if isinstance(value, datetime):
        return timestamp(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise TypeError("Bytes cannot be sent as JSON: pass text, or base64-encode them.")
    if isinstance(value, Iterable):
        return [to_json(item) for item in value]
    raise TypeError(f"{type(value).__name__} cannot be sent as JSON.")


def recipients(value: Any) -> Any:
    """Recipients as the API's list: one address becomes a list of one, any other sequence a list."""
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    return list(value)


def timestamp(value: Any) -> Any:
    """A datetime as ISO 8601 (naive ones are taken as UTC); text as is ("in 1 hour" works)."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return value


@dataclass(frozen=True)
class ClientConfig:
    api_key: str = field(repr=False)
    base_url: str
    timeout: float
    max_retries: int
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def create(
        cls,
        api_key: str | None,
        base_url: str | None,
        timeout: float,
        max_retries: int,
        headers: Mapping[str, str] | None,
    ) -> ClientConfig:
        key = (api_key or "").strip() or env("ISENT_API_KEY")
        if not key:
            raise IsentError(
                "missing_api_key",
                "Missing API key. Pass it to Isent(api_key) or set the ISENT_API_KEY environment variable.",
            )
        if max_retries < 0:
            raise ValueError("max_retries must be 0 or more.")
        url = (base_url or env("ISENT_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        return cls(key, url, float(timeout), max_retries, {k.lower(): v for k, v in (headers or {}).items()})

    def timeout_for(self, options: RequestOptions | None) -> float:
        timeout = (options or {}).get("timeout")
        return self.timeout if timeout is None else float(timeout)


@dataclass(frozen=True)
class RequestSpec(Generic[T]):
    """One operation call: what to send and how to read the answer."""

    method: Literal["GET", "POST", "PATCH", "DELETE"]
    path: str
    parse: Callable[[Mapping[str, Any]], T]
    query: Mapping[str, Any] | None = None
    body: Any = None
    """JSON body; ``None`` sends none."""
    idempotent: bool = False
    """The operation takes an Idempotency-Key: one is generated unless the caller passes one."""
    binary: bool = False
    """A successful response contains attachment bytes. Errors still use JSON."""


@dataclass(frozen=True)
class Prepared:
    method: str
    url: str
    headers: dict[str, str]
    content: bytes | None
    timeout: float
    max_retries: int
    retryable: bool


def _non_blank(value: str | None) -> str | None:
    return value if value is not None and value.strip() else None


def prepare(
    config: ClientConfig,
    spec: RequestSpec[Any],
    options: RequestOptions | None,
    idempotency_key: str | None = None,
) -> Prepared:
    options = options or {}
    extra = {k.lower(): v for k, v in (options.get("headers") or {}).items()}
    accept = "application/octet-stream" if spec.binary else "application/json"
    headers = {"accept": accept, "user-agent": USER_AGENT, **config.headers, **extra}
    headers["authorization"] = f"Bearer {config.api_key}"
    # An Idempotency-Key in the client's headers is never sent: a fixed key would turn every later send into a replay
    # of the first. Only emails.send, emails.batch and events.send carry a key.
    headers.pop("idempotency-key", None)
    key: str | None = None
    if spec.idempotent:
        # This call's key (option or header) overrides the generated one. A blank key counts as none: one is
        # generated, so a retried send always carries a key.
        key = _non_blank(idempotency_key) or _non_blank(extra.get("idempotency-key")) or uuid7()
        headers["idempotency-key"] = key
    content: bytes | None = None
    if spec.body is not None:
        headers["content-type"] = "application/json"
        content = json.dumps(to_json(spec.body), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    url = config.base_url + spec.path
    if spec.query:
        query = {k: _query_value(v) for k, v in spec.query.items() if v is not None and v is not NOT_GIVEN}
        if query:
            url += "?" + urlencode(query)
    max_retries = options.get("max_retries")
    return Prepared(
        method=spec.method,
        url=url,
        headers=headers,
        content=content,
        timeout=config.timeout_for(options),
        max_retries=config.max_retries if max_retries is None else max_retries,
        retryable=spec.method == "GET" or key is not None,
    )


def _query_value(value: Any) -> str:
    value = to_json(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def is_transient(status: int) -> bool:
    return status == 429 or (status >= 500 and status != 501)


def retry_delay(prepared: Prepared, attempt: int, transient: bool, retry_after: float | None) -> float | None:
    """Seconds to wait before the next attempt, or None to give up and report the error."""
    if not (prepared.retryable and transient and attempt < prepared.max_retries):
        return None
    if retry_after is not None:
        return None if retry_after > MAX_RETRY_AFTER else retry_after
    return backoff_delay(attempt)


def transport_error(prepared: Prepared, exc: httpx.RequestError) -> tuple[IsentError, bool]:
    """The error for a request that got no answer, and whether it may be retried."""
    if isinstance(exc, httpx.TimeoutException):
        return IsentError("timeout", f"No answer within {prepared.timeout:g} s."), True
    return IsentError("network_error", f"The request failed: {exc}"), isinstance(exc, httpx.TransportError)


def parse_response(spec: RequestSpec[T], response: httpx.Response) -> T | IsentError:
    """The parsed object of a success, or the error of any other answer."""
    status = response.status_code
    headers = response.headers
    body: Any = None
    parsed = True
    if spec.binary and response.is_success:
        body = {"content": response.content}
    elif response.content.strip():
        try:
            body = json.loads(response.content)
        except ValueError:
            parsed = False
    if not 200 <= status < 300:
        if parsed and isinstance(body, Mapping):
            name, message = body.get("name"), body.get("message")
            if isinstance(name, str) and isinstance(message, str):
                # status_code is the HTTP status: the body's copy is not trusted (mocks and proxies get it wrong).
                return IsentError(name, message, status_code=status, request_id=request_id_of(headers), headers=headers)
        reason = f" {response.reason_phrase}" if response.reason_phrase else ""
        return IsentError(
            "unknown_error",
            f"The API answered {status}{reason} without an error body.",
            status_code=status,
            request_id=request_id_of(headers),
            headers=headers,
        )
    if not parsed or not isinstance(body if body is not None else {}, Mapping):
        return IsentError(
            "unknown_error",
            "The API answered with a body that is not a JSON object.",
            status_code=status,
            request_id=request_id_of(headers),
            headers=headers,
        )
    result = spec.parse(body if body is not None else {})
    result._response = ResponseInfo(status_code=status, headers=headers)
    return result
