from __future__ import annotations

from collections.abc import AsyncIterator

from .._core import RequestSpec, encode_path
from .._model import Page, page_of
from .._models import AttachmentDownload, ReceivedEmail, ReceivedEmailDetail
from .._params import RequestOptions
from ._http import AsyncHttp, AsyncResource


class AsyncReceivedEmailAttachments(AsyncResource):
    async def download(
        self, id: str, attachment_id: str, *, request_options: RequestOptions | None = None
    ) -> AttachmentDownload:
        """Download one available attachment. The original bytes are in ``content``."""
        path = f"/received-emails/{encode_path(id)}/attachments/{encode_path(attachment_id)}"
        return await self._http.request(
            RequestSpec("GET", path, AttachmentDownload.from_dict, binary=True), request_options
        )


class AsyncReceivedEmails(AsyncResource):
    def __init__(self, http: AsyncHttp) -> None:
        super().__init__(http)
        self.attachments = AsyncReceivedEmailAttachments(http)

    async def list(
        self,
        *,
        limit: int | None = None,
        after: str | None = None,
        recipient: str | None = None,
        query: str | None = None,
        domain_id: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Page[ReceivedEmail]:
        """One page of received emails without content. ``GET /received-emails``"""
        return await self._http.request(_list_received(limit, after, recipient, query, domain_id), request_options)

    def iterate(
        self,
        *,
        limit: int | None = None,
        after: str | None = None,
        recipient: str | None = None,
        query: str | None = None,
        domain_id: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncIterator[ReceivedEmail]:
        """Every matching received email, fetching pages as you go."""
        return self._http.paginate(
            lambda cursor: _list_received(limit, cursor, recipient, query, domain_id), after, request_options
        )

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> ReceivedEmailDetail:
        """A received email with parsed content and attachment metadata. ``GET /received-emails/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/received-emails/{encode_path(id)}", ReceivedEmailDetail.from_dict), request_options
        )


def _list_received(
    limit: int | None, after: str | None, recipient: str | None, query: str | None, domain_id: str | None
) -> RequestSpec[Page[ReceivedEmail]]:
    return RequestSpec(
        "GET",
        "/received-emails",
        page_of(ReceivedEmail),
        query={"limit": limit, "after": after, "recipient": recipient, "query": query, "domain_id": domain_id},
    )
