# Made from isent/_async/client.py by scripts/unasync.py: edit that file, then run the script.
from __future__ import annotations

from collections.abc import Mapping
from types import TracebackType

import httpx

from .. import _core
from ._http import Http
from .api_keys import ApiKeys
from .broadcasts import Broadcasts
from .contacts import Contacts
from .domains import Domains
from .emails import Emails
from .events import Events
from .received_emails import ReceivedEmails
from .segments import Segments
from .suppressions import Suppressions
from .templates import Templates
from .topics import Topics
from .webhooks import Webhooks


class Isent:
    """The isent API client.

    ::

        isent = Isent("is_live_...")
        sent = isent.emails.send(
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

    emails: Emails
    received_emails: ReceivedEmails
    domains: Domains
    api_keys: ApiKeys
    contacts: Contacts
    segments: Segments
    topics: Topics
    broadcasts: Broadcasts
    templates: Templates
    events: Events
    webhooks: Webhooks
    suppressions: Suppressions

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float = _core.DEFAULT_TIMEOUT,
        max_retries: int = _core.DEFAULT_MAX_RETRIES,
        headers: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        config = _core.ClientConfig.create(api_key, base_url, timeout, max_retries, headers)
        self._http = Http(config, http_client)
        self.emails = Emails(self._http)
        self.received_emails = ReceivedEmails(self._http)
        self.domains = Domains(self._http)
        self.api_keys = ApiKeys(self._http)
        self.contacts = Contacts(self._http)
        self.segments = Segments(self._http)
        self.topics = Topics(self._http)
        self.broadcasts = Broadcasts(self._http)
        self.templates = Templates(self._http)
        self.events = Events(self._http)
        self.webhooks = Webhooks(self._http)
        self.suppressions = Suppressions(self._http)

    @property
    def base_url(self) -> str:
        return self._http.config.base_url

    def close(self) -> None:
        """Close the HTTP connections (unless you passed your own ``http_client``)."""
        self._http.close()

    def __enter__(self) -> Isent:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"Isent(base_url={self.base_url!r})"
