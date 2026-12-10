from __future__ import annotations

from dataclasses import dataclass

import httpx

__all__ = ["RateLimit", "ResponseInfo"]


@dataclass(frozen=True)
class RateLimit:
    """The ``ratelimit-*`` headers of a response."""

    limit: int
    """Requests allowed per window."""
    remaining: int
    """Requests left in this window."""
    reset: int
    """Seconds until the window resets."""


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip())
    except ValueError:
        return None


@dataclass(frozen=True)
class ResponseInfo:
    """What an API response said besides its body: ``obj.last_response`` on every returned object."""

    status_code: int
    headers: httpx.Headers
    """Every response header (case-insensitive)."""

    @property
    def request_id(self) -> str | None:
        """The platform request id, to quote to support."""
        return request_id_of(self.headers)

    @property
    def idempotent_replayed(self) -> bool:
        """True when the API answered a retried send from its idempotency store instead of sending again."""
        return str(self.headers.get("idempotent-replayed", "")).strip().lower() == "true"

    @property
    def rate_limit(self) -> RateLimit | None:
        """The rate limit after this request; ``None`` when the response does not carry it."""
        limit = _int(self.headers.get("ratelimit-limit"))
        remaining = _int(self.headers.get("ratelimit-remaining"))
        reset = _int(self.headers.get("ratelimit-reset"))
        if limit is None or remaining is None or reset is None:
            return None
        return RateLimit(limit=limit, remaining=remaining, reset=reset)


def request_id_of(headers: httpx.Headers) -> str | None:
    return headers.get("x-request-id") or headers.get("x-vercel-id") or None
