from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from typing import Literal

from .. import _core, webhooks
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import DeletedObject, Webhook, WebhookDelivery, WebhookWithSecret
from .._params import RequestOptions
from ._http import AsyncHttp, AsyncResource


class AsyncWebhookDeliveries(AsyncResource):
    async def list(
        self,
        id: str,
        *,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Page[WebhookDelivery]:
        """One page of an endpoint's deliveries, newest first. ``GET /webhooks/{id}/deliveries``"""
        return await self._http.request(_list_deliveries(id, limit, after), request_options)

    def iterate(
        self,
        id: str,
        *,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncIterator[WebhookDelivery]:
        """Every delivery of an endpoint, fetching pages as you go."""
        return self._http.paginate(lambda cursor: _list_deliveries(id, limit, cursor), after, request_options)

    async def replay(
        self, id: str, delivery_id: str, *, request_options: RequestOptions | None = None
    ) -> WebhookDelivery:
        """Send the same event again (same ``webhook-id``) as a new delivery, tried once right away.
        ``POST /webhooks/{id}/deliveries/{deliveryId}/replay``
        """
        path = f"/webhooks/{encode_path(id)}/deliveries/{encode_path(delivery_id)}/replay"
        return await self._http.request(RequestSpec("POST", path, WebhookDelivery.from_dict), request_options)


class AsyncWebhooks(AsyncResource):
    deliveries: AsyncWebhookDeliveries
    """The deliveries of an endpoint."""

    def __init__(self, http: AsyncHttp) -> None:
        super().__init__(http)
        self.deliveries = AsyncWebhookDeliveries(http)

    async def list(self, *, request_options: RequestOptions | None = None) -> Page[Webhook]:
        """Every endpoint, oldest first. ``GET /webhooks``"""
        return await self._http.request(RequestSpec("GET", "/webhooks", page_of(Webhook)), request_options)

    async def create(
        self,
        *,
        url: str,
        events: Iterable[str],
        description: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> WebhookWithSecret:
        """Create an endpoint; the answer carries its signing secret, shown only here. ``POST /webhooks``

        ``events`` are event types (see ``isent.webhooks.WEBHOOK_EVENT_TYPES``).
        """
        body = _core.compact({"url": url, "events": [*events], "description": description})
        return await self._http.request(
            RequestSpec("POST", "/webhooks", WebhookWithSecret.from_dict, body=body), request_options
        )

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Webhook:
        """An endpoint, without its secret. ``GET /webhooks/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/webhooks/{encode_path(id)}", Webhook.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        url: str | None = None,
        events: Iterable[str] | None = None,
        description: str | NotGiven | None = NOT_GIVEN,
        status: Literal["enabled", "disabled"] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Webhook:
        """Change an endpoint, or turn it off with ``status="disabled"``. ``PATCH /webhooks/{id}``

        ``description`` takes up to 200 characters (``None`` clears it).
        """
        body = _core.compact(
            {
                "url": url,
                "events": [*events] if events is not None else None,
                "description": description,
                "status": status,
            },
            nullable=("description",),
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/webhooks/{encode_path(id)}", Webhook.from_dict, body=body), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove an endpoint. ``DELETE /webhooks/{id}``"""
        return await self._http.request(
            RequestSpec("DELETE", f"/webhooks/{encode_path(id)}", DeletedObject.from_dict), request_options
        )

    async def rotate_secret(self, id: str, *, request_options: RequestOptions | None = None) -> WebhookWithSecret:
        """A new signing secret; the old one stops working at once. ``POST /webhooks/{id}/rotate-secret``"""
        return await self._http.request(
            RequestSpec("POST", f"/webhooks/{encode_path(id)}/rotate-secret", WebhookWithSecret.from_dict),
            request_options,
        )

    async def test(
        self,
        id: str,
        *,
        event: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> WebhookDelivery:
        """Send one signed sample event right away without retries or affecting endpoint failure status.
        ``POST /webhooks/{id}/test``
        """
        body = _core.compact({"event": event})
        return await self._http.request(
            RequestSpec("POST", f"/webhooks/{encode_path(id)}/test", WebhookDelivery.from_dict, body=body),
            request_options,
        )

    def verify(
        self,
        payload: str | bytes,
        headers: webhooks.WebhookHeaders,
        secret: str,
        *,
        tolerance: int = webhooks.DEFAULT_TOLERANCE,
    ) -> webhooks.WebhookEvent:
        """Verify a webhook request and return its event: the same as :func:`isent.webhooks.verify`."""
        return webhooks.verify(payload, headers, secret, tolerance=tolerance)


def _list_deliveries(id: str, limit: int | None, after: str | None) -> RequestSpec[Page[WebhookDelivery]]:
    path = f"/webhooks/{encode_path(id)}/deliveries"
    return RequestSpec("GET", path, page_of(WebhookDelivery), query={"limit": limit, "after": after})
