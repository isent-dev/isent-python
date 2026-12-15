from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Mapping
from datetime import datetime

from .. import _core
from .._core import RequestSpec, encode_path
from .._model import Page, page_of
from .._models import Email, EmailDetail, SandboxEmail, SandboxEventType, SendBatchResponse, SendEmailResponse
from .._params import AttachmentParam, BatchEmailParams, EmailTagParam, Recipients, RequestOptions, TemplateParam
from ._http import AsyncResource


class AsyncEmails(AsyncResource):
    async def send(
        self,
        *,
        to: Recipients,
        from_: str | None = None,
        subject: str | None = None,
        html: str | None = None,
        text: str | None = None,
        cc: Recipients | None = None,
        bcc: Recipients | None = None,
        reply_to: Recipients | None = None,
        tags: Iterable[EmailTagParam] | None = None,
        headers: Mapping[str, str] | None = None,
        attachments: Iterable[AttachmentParam] | None = None,
        scheduled_at: str | datetime | None = None,
        template: TemplateParam | None = None,
        idempotency_key: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> SendEmailResponse:
        """Send one email now, or at ``scheduled_at``. ``POST /emails``

        Pass ``from_``, ``subject`` and ``html`` or ``text``, or a published ``template``. Recipients are one address
        or a list of up to 50. ``headers`` are extra MIME headers, sent as given. ``scheduled_at`` is a datetime,
        ISO 8601, or natural language such as ``"in 1 hour"``, up to 30 days ahead.

        Attachments (see :class:`isent.Attachment`) are read, or downloaded with the call's timeout, before the
        request; a failure raises ``invalid_attachment`` (or ``timeout``) and sends nothing.

        Idempotent: a UUID v7 ``Idempotency-Key`` is sent for you and reused on retries. Pass ``idempotency_key`` to
        make a retry from your side (a job queue, a later process) return the first response instead of sending
        again.
        """
        body = _core.compact(
            {
                "from": from_,
                "to": _core.recipients(to),
                "cc": _core.recipients(cc),
                "bcc": _core.recipients(bcc),
                "reply_to": _core.recipients(reply_to),
                "subject": subject,
                "html": html,
                "text": text,
                "tags": list(tags) if tags is not None else None,
                "headers": headers,
                "scheduled_at": _core.timestamp(scheduled_at),
                "template": template,
            }
        )
        files = list(attachments) if attachments is not None else []
        if files:
            body["attachments"] = await self._http.encode_attachments(files, request_options)
        return await self._http.request(
            RequestSpec("POST", "/emails", SendEmailResponse.from_dict, body=body, idempotent=True),
            request_options,
            idempotency_key=idempotency_key,
        )

    async def simulate(
        self,
        *,
        from_: str,
        to: Recipients,
        subject: str,
        event: SandboxEventType,
        html: str | None = None,
        text: str | None = None,
        variables: Mapping[str, str] | None = None,
        request_options: RequestOptions | None = None,
    ) -> SandboxEmail:
        """Render an email and simulate one webhook event without delivery. ``POST /sandbox/emails``

        Use a test key without a domain restriction. Provide ``html`` or ``text``, optionally with variables.
        """
        body = _core.compact(
            {
                "from": from_,
                "to": _core.recipients(to),
                "subject": subject,
                "event": event,
                "html": html,
                "text": text,
                "variables": variables,
            }
        )
        return await self._http.request(
            RequestSpec("POST", "/sandbox/emails", SandboxEmail.from_dict, body=body), request_options
        )

    async def batch(
        self,
        emails: Iterable[BatchEmailParams],
        *,
        idempotency_key: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> SendBatchResponse:
        """Send 1 to 100 emails in one request, validated together. ``POST /emails/batch``

        Each email is a dict with the API's names (``from``, ``to``, ``reply_to`` ...), without attachments or
        scheduling (either raises ValueError before anything is sent). Idempotent, like :meth:`send`.
        """
        body = [_batch_item(email) for email in emails]
        return await self._http.request(
            RequestSpec("POST", "/emails/batch", SendBatchResponse.from_dict, body=body, idempotent=True),
            request_options,
            idempotency_key=idempotency_key,
        )

    async def list(
        self,
        *,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Page[Email]:
        """One page of sent emails, newest first, without content. ``GET /emails``"""
        return await self._http.request(_list_emails(limit, after), request_options)

    def iterate(
        self,
        *,
        limit: int | None = None,
        after: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncIterator[Email]:
        """Every sent email (from ``after`` on), fetching pages as you go."""
        return self._http.paginate(lambda cursor: _list_emails(limit, cursor), after, request_options)

    async def get(self, id: str, *, request_options: RequestOptions | None = None) -> EmailDetail:
        """An email with its content and delivery events. ``GET /emails/{id}``"""
        return await self._http.request(
            RequestSpec("GET", f"/emails/{encode_path(id)}", EmailDetail.from_dict), request_options
        )

    async def update(
        self,
        id: str,
        *,
        scheduled_at: str | datetime,
        request_options: RequestOptions | None = None,
    ) -> Email:
        """Reschedule a scheduled email. ``PATCH /emails/{id}``"""
        body = {"scheduled_at": _core.timestamp(scheduled_at)}
        return await self._http.request(
            RequestSpec("PATCH", f"/emails/{encode_path(id)}", Email.from_dict, body=body), request_options
        )

    async def cancel(self, id: str, *, request_options: RequestOptions | None = None) -> Email:
        """Cancel a scheduled email. ``POST /emails/{id}/cancel``"""
        return await self._http.request(
            RequestSpec("POST", f"/emails/{encode_path(id)}/cancel", Email.from_dict), request_options
        )


def _list_emails(limit: int | None, after: str | None) -> RequestSpec[Page[Email]]:
    return RequestSpec("GET", "/emails", page_of(Email), query={"limit": limit, "after": after})


def _batch_item(email: BatchEmailParams) -> dict[str, object]:
    """One email of a batch with the API's names. Raises ValueError, before anything is sent, for attachments or
    ``scheduled_at``: the API takes neither in a batch (send those emails with :meth:`AsyncEmails.send`)."""
    item = dict(email)
    for key in ("attachments", "scheduled_at"):
        if key in item:
            raise ValueError(f"emails.batch takes no {key}: send that email with emails.send.")
    if "from_" in item:
        item["from"] = item.pop("from_")
    for key in ("to", "cc", "bcc", "reply_to"):
        if key in item:
            item[key] = _core.recipients(item[key])
    return item
