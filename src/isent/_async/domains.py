from __future__ import annotations

from typing import Literal

from .. import _core
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import DeletedObject, Domain
from .._params import RequestOptions
from ._http import AsyncResource


class AsyncDomains(AsyncResource):
    async def list(self, *, request_options: RequestOptions | None = None) -> Page[Domain]:
        """Every domain, oldest first (without DNS records). ``GET /domains``"""
        return await self._http.request(RequestSpec("GET", "/domains", page_of(Domain)), request_options)

    async def create(
        self,
        *,
        name: str,
        region: str | None = None,
        return_path: str | None = None,
        open_tracking: bool | None = None,
        click_tracking: bool | None = None,
        tls: Literal["opportunistic", "enforced"] | None = None,
        tracking_subdomain: str | None = None,
        receiving: bool | None = None,
        request_options: RequestOptions | None = None,
    ) -> Domain:
        """Add a domain; the answer lists the DNS records to publish. ``POST /domains``

        ``region`` is a sending region such as ``us-east-1``; ``return_path`` the MAIL FROM subdomain (default
        ``send``); ``tracking_subdomain`` the subdomain for branded open and click tracking links.
        """
        body = _core.compact(
            {
                "name": name,
                "region": region,
                "return_path": return_path,
                "open_tracking": open_tracking,
                "click_tracking": click_tracking,
                "tls": tls,
                "tracking_subdomain": tracking_subdomain,
                "receiving": receiving,
            }
        )
        return await self._http.request(RequestSpec("POST", "/domains", Domain.from_dict, body=body), request_options)

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Domain:
        """A domain with its DNS records and their status. ``GET /domains/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/domains/{encode_path(id)}", Domain.from_dict), request_options
        )

    async def verify(self, id: str, *, request_options: RequestOptions | None = None) -> Domain:
        """Check every DNS record now. ``POST /domains/{id}/verify``"""
        return await self._http.request(
            RequestSpec("POST", f"/domains/{encode_path(id)}/verify", Domain.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        open_tracking: bool | None = None,
        click_tracking: bool | None = None,
        tls: Literal["opportunistic", "enforced"] | None = None,
        tracking_subdomain: str | NotGiven | None = NOT_GIVEN,
        sending: bool | None = None,
        receiving: bool | None = None,
        ip_pool: Literal["shared", "dedicated"] | None = None,
        dedicated_ip_id: str | NotGiven | None = NOT_GIVEN,
        request_options: RequestOptions | None = None,
    ) -> Domain:
        """Change a domain's settings. ``PATCH /domains/{id}``

        ``ip_pool`` sends from the shared pool or the team's dedicated IP in the domain's region;
        ``dedicated_ip_id`` picks one of the team's dedicated IPs (``None`` clears it); ``tracking_subdomain`` the
        subdomain for branded open and click tracking links (``None`` removes it).
        """
        body = _core.compact(
            {
                "open_tracking": open_tracking,
                "click_tracking": click_tracking,
                "tls": tls,
                "tracking_subdomain": tracking_subdomain,
                "sending": sending,
                "receiving": receiving,
                "ip_pool": ip_pool,
                "dedicated_ip_id": dedicated_ip_id,
            },
            nullable=("tracking_subdomain", "dedicated_ip_id"),
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/domains/{encode_path(id)}", Domain.from_dict, body=body), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove a domain. Its queued and scheduled emails are canceled (status ``canceled``, with the reason in
        ``error``). ``DELETE /domains/{id}``
        """
        return await self._http.request(
            RequestSpec("DELETE", f"/domains/{encode_path(id)}", DeletedObject.from_dict), request_options
        )
