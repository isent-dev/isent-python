from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Mapping

from .. import _core
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import Contact, ContactTopic, DeletedObject
from .._params import RequestOptions, TopicSubscriptionParam
from ._http import AsyncHttp, AsyncResource

PropertyValue = str | int | float | bool | None


class AsyncContactTopics(AsyncResource):
    async def list(self, id: str, *, request_options: RequestOptions | None = None) -> Page[ContactTopic]:
        """A contact's subscription to every topic. ``GET /contacts/{id}/topics``

        ``id`` is the contact's id or email address.
        """
        return await self._http.request(
            RequestSpec("GET", f"/contacts/{encode_path(id)}/topics", page_of(ContactTopic)), request_options
        )

    async def update(
        self,
        id: str,
        topics: Iterable[TopicSubscriptionParam],
        *,
        request_options: RequestOptions | None = None,
    ) -> Page[ContactTopic]:
        """Subscribe or unsubscribe; answers the subscriptions after the change. ``PATCH /contacts/{id}/topics``

        ``topics`` is a list of ``{"id": topic_id, "subscribed": bool}``.
        """
        body = [dict(topic) for topic in topics]
        return await self._http.request(
            RequestSpec("PATCH", f"/contacts/{encode_path(id)}/topics", page_of(ContactTopic), body=body),
            request_options,
        )


class AsyncContacts(AsyncResource):
    topics: AsyncContactTopics
    """A contact's topic subscriptions."""

    def __init__(self, http: AsyncHttp) -> None:
        super().__init__(http)
        self.topics = AsyncContactTopics(http)

    async def list(
        self,
        *,
        search: str | None = None,
        segment_id: str | None = None,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Page[Contact]:
        """One page of contacts, newest first. ``GET /contacts``"""
        return await self._http.request(_list_contacts(search, segment_id, limit, after), request_options)

    def iterate(
        self,
        *,
        search: str | None = None,
        segment_id: str | None = None,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncIterator[Contact]:
        """Every matching contact, fetching pages as you go."""
        return self._http.paginate(
            lambda cursor: _list_contacts(search, segment_id, limit, cursor), after, request_options
        )

    async def create(
        self,
        *,
        email: str,
        first_name: str | None = None,
        last_name: str | None = None,
        unsubscribed: bool | None = None,
        properties: Mapping[str, PropertyValue] | None = None,
        topics: Iterable[TopicSubscriptionParam] | None = None,
        segment_ids: Iterable[str] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Contact:
        """Add a contact. ``POST /contacts``

        ``properties`` are your own fields, keys sent exactly as given; ``topics`` subscriptions such as
        ``[{"id": "top_...", "subscribed": True}]``; ``segment_ids`` the segments to add the contact to.
        """
        body = _core.compact(
            {
                "email": email,
                "first_name": first_name,
                "last_name": last_name,
                "unsubscribed": unsubscribed,
                "properties": dict(properties) if properties is not None else None,
                "topics": [dict(topic) for topic in topics] if topics is not None else None,
                "segment_ids": [*segment_ids] if segment_ids is not None else None,
            }
        )
        return await self._http.request(RequestSpec("POST", "/contacts", Contact.from_dict, body=body), request_options)

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Contact:
        """A contact by id or email address. ``GET /contacts/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/contacts/{encode_path(id)}", Contact.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        first_name: str | NotGiven | None = NOT_GIVEN,
        last_name: str | NotGiven | None = NOT_GIVEN,
        unsubscribed: bool | None = None,
        properties: Mapping[str, PropertyValue] | None = None,
        topics: Iterable[TopicSubscriptionParam] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Contact:
        """Change a contact (by id or email address); ``properties`` are merged. ``PATCH /contacts/{id}``

        ``None`` clears a name. ``unsubscribed=True`` unsubscribes from every broadcast.
        """
        body = _core.compact(
            {
                "first_name": first_name,
                "last_name": last_name,
                "unsubscribed": unsubscribed,
                "properties": dict(properties) if properties is not None else None,
                "topics": [dict(topic) for topic in topics] if topics is not None else None,
            },
            nullable=("first_name", "last_name"),
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/contacts/{encode_path(id)}", Contact.from_dict, body=body), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove a contact, by id or email address. ``DELETE /contacts/{id}``"""
        return await self._http.request(
            RequestSpec("DELETE", f"/contacts/{encode_path(id)}", DeletedObject.from_dict), request_options
        )


def _list_contacts(
    search: str | None, segment_id: str | None, limit: int | None, after: str | None
) -> RequestSpec[Page[Contact]]:
    query = {"search": search, "segment_id": segment_id, "limit": limit, "after": after}
    return RequestSpec("GET", "/contacts", page_of(Contact), query=query)
