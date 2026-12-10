from __future__ import annotations

from typing import TYPE_CHECKING, Literal, get_args

if TYPE_CHECKING:
    import httpx

__all__ = ["API_ERROR_NAMES", "CLIENT_ERROR_NAMES", "ApiErrorName", "ClientErrorName", "IsentError", "IsentErrorName"]

ApiErrorName = Literal[
    "validation_error",
    "missing_api_key",
    "invalid_api_key",
    "restricted_api_key",
    "forbidden",
    "not_found",
    "conflict",
    "rate_limit_exceeded",
    "daily_quota_exceeded",
    "monthly_quota_exceeded",
    "plan_limit_reached",
    "sending_restricted",
    "daily_limit_reached",
    "email_not_verified",
    "sending_paused",
    "invalid_from_address",
    "invalid_attachment",
    "invalid_scheduled_at",
    "invalid_idempotency_key",
    "invalid_idempotent_request",
    "concurrent_idempotent_requests",
    "invalid_signature",
    "not_implemented",
    "internal_server_error",
]
"""Every ``name`` the API answers with in an error body (the ``ApiError`` enum of the OpenAPI document)."""

ClientErrorName = Literal["missing_api_key", "network_error", "timeout", "invalid_attachment", "unknown_error"]
"""Names the SDK uses for failures without an API error body.

- ``missing_api_key``: no key was given and ``ISENT_API_KEY`` is not set;
- ``network_error``: the request could not be sent or the connection dropped;
- ``timeout``: no answer within the timeout;
- ``invalid_attachment``: an attachment could not be read or downloaded (nothing was sent);
- ``unknown_error``: the API answered without the usual JSON error body.
"""

IsentErrorName = ApiErrorName | ClientErrorName

API_ERROR_NAMES: frozenset[str] = frozenset(get_args(ApiErrorName))
CLIENT_ERROR_NAMES: frozenset[str] = frozenset(get_args(ClientErrorName))


class IsentError(Exception):
    """Every failure, from the API or from the client.

    Branch on ``name``, not on the message: it is the API's error name (``validation_error``, ``not_found``,
    ``rate_limit_exceeded`` ...) or a client error name (``network_error``, ``timeout``, ``invalid_attachment``,
    ``missing_api_key``, ``unknown_error``). Names the SDK does not know yet are kept as the API sent them.
    """

    name: IsentErrorName | str
    """The error name."""
    message: str
    status_code: int | None
    """The HTTP status; ``None`` when no response arrived."""
    request_id: str | None
    """The platform request id (``x-request-id``), to quote to support."""
    headers: httpx.Headers | None
    """The error response's headers; ``None`` when no response arrived."""

    def __init__(
        self,
        name: IsentErrorName | str,
        message: str,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
        headers: httpx.Headers | None = None,
    ) -> None:
        super().__init__(message)
        self.name = name
        self.message = message
        self.status_code = status_code
        self.request_id = request_id
        self.headers = headers

    def __str__(self) -> str:
        status = f" ({self.status_code})" if self.status_code is not None else ""
        return f"{self.name}{status}: {self.message}"

    def __repr__(self) -> str:
        return (
            f"IsentError(name={self.name!r}, message={self.message!r}, status_code={self.status_code!r}, "
            f"request_id={self.request_id!r})"
        )
