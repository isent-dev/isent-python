from __future__ import annotations

from collections.abc import Mapping
from types import TracebackType

import httpx

from .. import _core
from ._http import AsyncHttp
from .api_keys import AsyncApiKeys
from .broadcasts import AsyncBroadcasts
from .contacts import AsyncContacts
from .domains import AsyncDomains
from .emails import AsyncEmails
from .events import AsyncEvents
from .received_emails import AsyncReceivedEmails
from .segments import AsyncSegments
from .suppressions import AsyncSuppressions
from .templates import AsyncTemplates
from .topics import AsyncTopics
from .webhooks import AsyncWebhooks


class AsyncIsent:
    """The isent API client, for asyncio.

    ::

        isent = AsyncIsent("is_live_...")
        sent = await isent.emails.send(
            from_="Acme <hello@mail.acme.com>", to="amira@example.com", subject="Welcome", html="<p>Hi</p>"
        )

    Args:
        api_key: An ``is_live_`` or ``is_test_`` key. Default: the ``ISENT_API_KEY`` environment variable.
        base_url: Default ``https://api.isent.dev/v1``, or the ``ISENT_BASE_URL`` environment variable.
        timeout: Seconds per attempt (each of connect, read, write and pool). Default 30.
        max_retries: Retries after the first attempt, for GETs and idempotent sends only. Default 2.
        headers: Headers sent with every request.
        http_client: Your own ``httpx`` client (proxies, transports, limits). You close it; the SDK closes only
            the client it creates.

    Raises:
        IsentError: ``missing_api_key`` when there is no key.
    """

    emails: AsyncEmails
    received_emails: AsyncReceivedEmails
    domains: AsyncDomains
    api_keys: AsyncApiKeys
    contacts: AsyncContacts
    segments: AsyncSegments
    topics: AsyncTopics
    broadcasts: AsyncBroadcasts
    templates: AsyncTemplates
    events: AsyncEvents
    webhooks: AsyncWebhooks
    suppressions: AsyncSuppressions

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float = _core.DEFAULT_TIMEOUT,
        max_retries: int = _core.DEFAULT_MAX_RETRIES,
        headers: Mapping[str, str] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        config = _core.ClientConfig.create(api_key, base_url, timeout, max_retries, headers)
        self._http = AsyncHttp(config, http_client)
        self.emails = AsyncEmails(self._http)
        self.received_emails = AsyncReceivedEmails(self._http)
        self.domains = AsyncDomains(self._http)
        self.api_keys = AsyncApiKeys(self._http)
        self.contacts = AsyncContacts(self._http)
        self.segments = AsyncSegments(self._http)
        self.topics = AsyncTopics(self._http)
        self.broadcasts = AsyncBroadcasts(self._http)
        self.templates = AsyncTemplates(self._http)
        self.events = AsyncEvents(self._http)
        self.webhooks = AsyncWebhooks(self._http)
        self.suppressions = AsyncSuppressions(self._http)

    @property
    def base_url(self) -> str:
        return self._http.config.base_url

    async def aclose(self) -> None:
        """Close the HTTP connections (unless you passed your own ``http_client``)."""
        await self._http.aclose()

    async def __aenter__(self) -> AsyncIsent:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return f"AsyncIsent(base_url={self.base_url!r})"
