from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

from .. import _core
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import Broadcast, DeletedObject
from .._params import RequestOptions
from ._http import AsyncResource

_NULLABLE = ("segment_id", "topic_id", "template_id", "from", "reply_to", "preview_text", "html", "text")


class AsyncBroadcasts(AsyncResource):
    async def list(
        self,
        *,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Page[Broadcast]:
        """One page of broadcasts, newest first. ``GET /broadcasts``"""
        return await self._http.request(_list_broadcasts(limit, after), request_options)

    def iterate(
        self,
        *,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncIterator[Broadcast]:
        """Every broadcast, fetching pages as you go."""
        return self._http.paginate(lambda cursor: _list_broadcasts(limit, cursor), after, request_options)

    async def create(
        self,
        *,
        name: str,
        segment_id: str | NotGiven | None = NOT_GIVEN,
        topic_id: str | NotGiven | None = NOT_GIVEN,
        template_id: str | NotGiven | None = NOT_GIVEN,
        from_: str | NotGiven | None = NOT_GIVEN,
        reply_to: str | NotGiven | None = NOT_GIVEN,
        subject: str | None = None,
        preview_text: str | NotGiven | None = NOT_GIVEN,
        html: str | NotGiven | None = NOT_GIVEN,
        text: str | NotGiven | None = NOT_GIVEN,
        request_options: RequestOptions | None = None,
    ) -> Broadcast:
        """Create a draft. ``POST /broadcasts``

        ``segment_id`` is the audience (``None``: every contact); ``topic_id`` limits it to the contacts subscribed
        to a topic.
        """
        body = _core.compact(
            {
                "name": name,
                "segment_id": segment_id,
                "topic_id": topic_id,
                "template_id": template_id,
                "from": from_,
                "reply_to": reply_to,
                "subject": subject,
                "preview_text": preview_text,
                "html": html,
                "text": text,
            },
            nullable=_NULLABLE,
        )
        return await self._http.request(
            RequestSpec("POST", "/broadcasts", Broadcast.from_dict, body=body), request_options
        )

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Broadcast:
        """A broadcast. ``GET /broadcasts/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/broadcasts/{encode_path(id)}", Broadcast.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        name: str | None = None,
        segment_id: str | NotGiven | None = NOT_GIVEN,
        topic_id: str | NotGiven | None = NOT_GIVEN,
        template_id: str | NotGiven | None = NOT_GIVEN,
        from_: str | NotGiven | None = NOT_GIVEN,
        reply_to: str | NotGiven | None = NOT_GIVEN,
        subject: str | None = None,
        preview_text: str | NotGiven | None = NOT_GIVEN,
        html: str | NotGiven | None = NOT_GIVEN,
        text: str | NotGiven | None = NOT_GIVEN,
        request_options: RequestOptions | None = None,
    ) -> Broadcast:
        """Change a draft (``None`` clears a field). ``PATCH /broadcasts/{id}``"""
        body = _core.compact(
            {
                "name": name,
                "segment_id": segment_id,
                "topic_id": topic_id,
                "template_id": template_id,
                "from": from_,
                "reply_to": reply_to,
                "subject": subject,
                "preview_text": preview_text,
                "html": html,
                "text": text,
            },
            nullable=_NULLABLE,
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/broadcasts/{encode_path(id)}", Broadcast.from_dict, body=body), request_options
        )

    async def send(
        self,
        id: str,
        *,
        scheduled_at: str | datetime | None = None,
        request_options: RequestOptions | None = None,
    ) -> Broadcast:
        """Send a draft now, or at ``scheduled_at`` (a datetime, ISO 8601 or "in 1 hour").

        ``POST /broadcasts/{id}/send``
        """
        body = _core.compact({"scheduled_at": _core.timestamp(scheduled_at)})
        return await self._http.request(
            RequestSpec("POST", f"/broadcasts/{encode_path(id)}/send", Broadcast.from_dict, body=body), request_options
        )

    async def cancel(self, id: str, *, request_options: RequestOptions | None = None) -> Broadcast:
        """Cancel a scheduled, held or sending broadcast. ``POST /broadcasts/{id}/cancel``"""
        return await self._http.request(
            RequestSpec("POST", f"/broadcasts/{encode_path(id)}/cancel", Broadcast.from_dict), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove a draft or canceled broadcast. ``DELETE /broadcasts/{id}``"""
        return await self._http.request(
            RequestSpec("DELETE", f"/broadcasts/{encode_path(id)}", DeletedObject.from_dict), request_options
        )


def _list_broadcasts(limit: int | None, after: str | None) -> RequestSpec[Page[Broadcast]]:
    return RequestSpec("GET", "/broadcasts", page_of(Broadcast), query={"limit": limit, "after": after})
