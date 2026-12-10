from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal

from .. import _core
from .._core import RequestSpec, encode_path
from .._model import Page, page_of
from .._models import DeletedSuppression, Suppression
from .._params import RequestOptions
from ._http import AsyncResource

Reason = Literal["bounce", "complaint", "unsubscribe", "manual"]


class AsyncSuppressions(AsyncResource):
    async def list(
        self,
        *,
        reason: Reason | None = None,
        search: str | None = None,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Page[Suppression]:
        """One page of suppressed addresses, newest first. ``GET /suppressions``"""
        return await self._http.request(_list_suppressions(reason, search, limit, after), request_options)

    def iterate(
        self,
        *,
        reason: Reason | None = None,
        search: str | None = None,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncIterator[Suppression]:
        """Every matching suppression, fetching pages as you go."""
        return self._http.paginate(
            lambda cursor: _list_suppressions(reason, search, limit, cursor), after, request_options
        )

    async def create(
        self,
        *,
        email: str,
        detail: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Suppression:
        """Suppress an address (answers the existing entry when it is already listed). ``POST /suppressions``"""
        body = _core.compact({"email": email, "detail": detail})
        return await self._http.request(
            RequestSpec("POST", "/suppressions", Suppression.from_dict, body=body), request_options
        )

    async def delete(self, email: str, *, request_options: RequestOptions | None = None) -> DeletedSuppression:
        """Unsuppress an address (or an id): isent can send to it again. ``DELETE /suppressions/{email}``

        Complaint suppressions cannot be removed: they raise ``conflict`` (409).
        """
        return await self._http.request(
            RequestSpec("DELETE", f"/suppressions/{encode_path(email)}", DeletedSuppression.from_dict), request_options
        )


def _list_suppressions(
    reason: str | None, search: str | None, limit: int | None, after: str | None
) -> RequestSpec[Page[Suppression]]:
    query = {"reason": reason, "search": search, "limit": limit, "after": after}
    return RequestSpec("GET", "/suppressions", page_of(Suppression), query=query)
