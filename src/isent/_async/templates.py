from __future__ import annotations

from collections.abc import Iterable

from .. import _core
from .._core import NOT_GIVEN, NotGiven, RequestSpec, encode_path
from .._model import Page, page_of
from .._models import DeletedObject, Template
from .._params import RequestOptions, TemplateVariableParam
from ._http import AsyncResource


class AsyncTemplates(AsyncResource):
    async def list(self, *, request_options: RequestOptions | None = None) -> Page[Template]:
        """Every template, last updated first. ``GET /templates``"""
        return await self._http.request(RequestSpec("GET", "/templates", page_of(Template)), request_options)

    async def create(
        self,
        *,
        name: str,
        alias: str | None = None,
        subject: str | None = None,
        preview_text: str | None = None,
        from_: str | None = None,
        reply_to: str | None = None,
        html: str | None = None,
        text: str | None = None,
        variables: Iterable[TemplateVariableParam] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Template:
        """Create a draft; publish it to send with it. ``POST /templates``

        ``alias`` is a readable id (``welcome``) to send and fetch it by; ``preview_text`` the preheader inbox lists
        show after the subject (sends add it to the top of the html, hidden). ``variables`` declare the
        ``{{placeholders}}``, such as ``[{"key": "first_name", "type": "string", "fallback": "there"}]``; a variable's
        ``type`` is ``string``, ``number``, ``url`` or ``date``, and ``"required": True`` makes sends fail without it.
        """
        body = _core.compact(
            {
                "name": name,
                "alias": alias,
                "subject": subject,
                "preview_text": preview_text,
                "from": from_,
                "reply_to": reply_to,
                "html": html,
                "text": text,
                "variables": [dict(v) for v in variables] if variables is not None else None,
            }
        )
        return await self._http.request(
            RequestSpec("POST", "/templates", Template.from_dict, body=body), request_options
        )

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> Template:
        """A template by id or alias. ``GET /templates/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/templates/{encode_path(id)}", Template.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        name: str | None = None,
        alias: str | NotGiven | None = NOT_GIVEN,
        subject: str | None = None,
        preview_text: str | NotGiven | None = NOT_GIVEN,
        from_: str | NotGiven | None = NOT_GIVEN,
        reply_to: str | NotGiven | None = NOT_GIVEN,
        html: str | None = None,
        text: str | NotGiven | None = NOT_GIVEN,
        variables: Iterable[TemplateVariableParam] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Template:
        """Change the draft (by id or alias; ``None`` clears a field); the published version stays until you publish.
        ``PATCH /templates/{id}``

        Setting ``html`` makes the template an html template (``editor`` ``html``).
        """
        body = _core.compact(
            {
                "name": name,
                "alias": alias,
                "subject": subject,
                "preview_text": preview_text,
                "from": from_,
                "reply_to": reply_to,
                "html": html,
                "text": text,
                "variables": [dict(v) for v in variables] if variables is not None else None,
            },
            nullable=("alias", "preview_text", "from", "reply_to", "text"),
        )
        return await self._http.request(
            RequestSpec("PATCH", f"/templates/{encode_path(id)}", Template.from_dict, body=body), request_options
        )

    async def publish(self, id: str, *, request_options: RequestOptions | None = None) -> Template:
        """Snapshot the draft as the version sends use. ``POST /templates/{id}/publish``"""
        return await self._http.request(
            RequestSpec("POST", f"/templates/{encode_path(id)}/publish", Template.from_dict), request_options
        )

    async def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Remove a template. ``DELETE /templates/{id}``"""
        return await self._http.request(
            RequestSpec("DELETE", f"/templates/{encode_path(id)}", DeletedObject.from_dict), request_options
        )
