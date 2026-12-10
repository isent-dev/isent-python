from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .. import _core
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import DeletedObject, Segment, SegmentContactRemoved, SegmentContactsAdded
from .._params import RequestOptions
from ._http import AsyncHttp, AsyncResource


class AsyncSegmentContacts(AsyncResource):
    async def add(
        self,
        id: str,
        *,
        contact_ids: Iterable[str] | None = None,
        emails: Iterable[str] | None = None,
        request_options: RequestOptions | None = None,
    ) -> SegmentContactsAdded:
        """Add up to 1000 contacts by id and 1000 by email; unknown ones are skipped.

        ``POST /segments/{id}/contacts``
        """
        body = _core.compact(
            {
                "contact_ids": [*contact_ids] if contact_ids is not None else None,
                "emails": [*emails] if emails is not None else None,
            }
        )
        return await self._http.request(
            RequestSpec("POST", f"/segments/{encode_path(id)}/contacts", SegmentContactsAdded.from_dict, body=body),
            request_options,
        )

    async def remove(
        self, id: str, contact_id: str, *, request_options: RequestOptions | None = None
    ) -> SegmentContactRemoved:
        """Take a contact out of a segment. ``DELETE /segments/{id}/contacts/{contactId}``"""
        path = f"/segments/{encode_path(id)}/contacts/{encode_path(contact_id)}"
        return await self._http.request(RequestSpec("DELETE", path, SegmentContactRemoved.from_dict), request_options)


class AsyncSegments(AsyncResource):
    contacts: AsyncSegmentContacts
    """The contacts of a segment."""

    def __init__(self, http: AsyncHttp) -> None:
        super().__init__(http)
        self.contacts = AsyncSegmentContacts(http)

    async def list(self, *, request_options: RequestOptions | None = None) -> Page[Segment]:
        """Every segment, oldest first. ``GET /segments``"""
        return await self._http.request(RequestSpec("GET", "/segments", page_of(Segment)), request_options)

    async def create(
        self,
        *,
        name: str,
        filter: Mapping[str, Any] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Segment:
        """Create a segment; ``filter`` is sent as given. ``POST /segments``"""
        body = _core.compact({"name": name, "filter": dict(filter) if filter is not None else None})
        return await self._http.request(RequestSpec("POST", "/segments", Segment.from_dict, body=body), request_options)

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Segment:
        """A segment. ``GET /segments/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/segments/{encode_path(id)}", Segment.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        name: str | None = None,
        filter: Mapping[str, Any] | NotGiven | None = NOT_GIVEN,
        request_options: RequestOptions | None = None,
    ) -> Segment:
        """Rename a segment or change its ``filter`` (``None`` clears it). ``PATCH /segments/{id}``"""
        body = _core.compact(
            {"name": name, "filter": dict(filter) if isinstance(filter, Mapping) else filter},
            nullable=("filter",),
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/segments/{encode_path(id)}", Segment.from_dict, body=body), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove a segment; its contacts stay. ``DELETE /segments/{id}``"""
        return await self._http.request(
            RequestSpec("DELETE", f"/segments/{encode_path(id)}", DeletedObject.from_dict), request_options
        )
