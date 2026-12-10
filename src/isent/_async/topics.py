from __future__ import annotations

from typing import Literal

from .. import _core
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import DeletedObject, Topic
from .._params import RequestOptions
from ._http import AsyncResource


class AsyncTopics(AsyncResource):
    async def list(self, *, request_options: RequestOptions | None = None) -> Page[Topic]:
        """Every topic, oldest first. ``GET /topics``"""
        return await self._http.request(RequestSpec("GET", "/topics", page_of(Topic)), request_options)

    async def create(
        self,
        *,
        name: str,
        description: str | None = None,
        default_subscription: Literal["opt_in", "opt_out"] | None = None,
        visibility: Literal["public", "private"] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Topic:
        """Create a topic contacts can subscribe to. ``POST /topics``"""
        body = _core.compact(
            {
                "name": name,
                "description": description,
                "default_subscription": default_subscription,
                "visibility": visibility,
            }
        )
        return await self._http.request(RequestSpec("POST", "/topics", Topic.from_dict, body=body), request_options)

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Topic:
        """A topic. ``GET /topics/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/topics/{encode_path(id)}", Topic.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        name: str | None = None,
        description: str | NotGiven | None = NOT_GIVEN,
        default_subscription: Literal["opt_in", "opt_out"] | None = None,
        visibility: Literal["public", "private"] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Topic:
        """Change a topic (``description=None`` clears it). ``PATCH /topics/{id}``"""
        body = _core.compact(
            {
                "name": name,
                "description": description,
                "default_subscription": default_subscription,
                "visibility": visibility,
            },
            nullable=("description",),
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/topics/{encode_path(id)}", Topic.from_dict, body=body), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove a topic. ``DELETE /topics/{id}``"""
        return await self._http.request(
            RequestSpec("DELETE", f"/topics/{encode_path(id)}", DeletedObject.from_dict), request_options
        )
