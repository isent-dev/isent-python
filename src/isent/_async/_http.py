from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from typing import Any, TypeVar

import httpx

from .. import _attachments, _core
from .._errors import IsentError
from .._model import HasId, Model, Page
from .._params import AttachmentParam, RequestOptions

T = TypeVar("T", bound=Model)
ItemT = TypeVar("ItemT", bound=HasId)


class AsyncHttp:
    """Sends requests with retries, walks pages and downloads URL attachments."""

    def __init__(self, config: _core.ClientConfig, client: httpx.AsyncClient | None) -> None:
        self.config = config
        self._owns_client = client is None
        self.client = client if client is not None else httpx.AsyncClient(timeout=config.timeout)

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def request(
        self,
        spec: _core.RequestSpec[T],
        options: RequestOptions | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> T:
        prepared = _core.prepare(self.config, spec, options, idempotency_key)
        attempt = 0
        while True:
            retry_after: float | None = None
            try:
                response = await self.client.request(
                    prepared.method,
                    prepared.url,
                    headers=prepared.headers,
                    content=prepared.content,
                    timeout=prepared.timeout,
                    # Never follow a redirect, even with a caller's client set to: the key would go along.
                    follow_redirects=False,
                )
            except httpx.RequestError as exc:
                error, transient = _core.transport_error(prepared, exc)
            else:
                outcome = _core.parse_response(spec, response)
                if not isinstance(outcome, IsentError):
                    return outcome
                error, transient = outcome, _core.is_transient(response.status_code)
                retry_after = _core.parse_retry_after(response.headers.get("retry-after"))
            delay = _core.retry_delay(prepared, attempt, transient, retry_after)
            if delay is None:
                raise error
            await _core.asleep(delay)
            attempt += 1

    async def paginate(
        self,
        page: Callable[[str | None], _core.RequestSpec[Page[ItemT]]],
        after: str | None,
        options: RequestOptions | None,
    ) -> AsyncIterator[ItemT]:
        cursor = after
        while True:
            result = await self.request(page(cursor), options)
            for item in result.data:
                yield item
            if not result.has_more or not result.data:
                return
            cursor = result.data[-1].id

    async def encode_attachments(
        self, attachments: Sequence[AttachmentParam], options: RequestOptions | None
    ) -> list[dict[str, str]]:
        """Every attachment as the API takes it; URLs are downloaded with the call's timeout."""
        timeout = self.config.timeout_for(options)
        encoded: list[dict[str, str]] = []
        for attachment in attachments:
            if _attachments.is_url(attachment):
                encoded.append(await self._download(attachment, timeout))
            else:
                encoded.append(_attachments.encode_local(attachment))
        return encoded

    async def _download(self, attachment: Mapping[str, Any], timeout: float) -> dict[str, str]:
        """Downloads a URL attachment: redirects followed by hand (http and https only), reading stopped past 3 MB."""
        url = _attachments.parse_url(attachment["url"])
        raw_filename = attachment.get("filename")
        raw_override_type = attachment.get("content_type")
        raw_content_id = attachment.get("content_id")
        normalized_attachment: dict[str, str | None] = {
            "filename": None if raw_filename is None else str(raw_filename),
            "content_type": None if raw_override_type is None else str(raw_override_type),
            "content_id": None if raw_content_id is None else str(raw_content_id),
        }
        shown = _attachments.shown_url(url)
        current = url
        failure: IsentError | None = None
        for hops in range(_attachments.MAX_REDIRECTS + 1):
            # Construct httpx.Request directly (bypassing client.build_request) so client-default headers, query
            # parameters, cookies, and auth never travel to third-party attachment hosts.
            try:
                parsed_url = httpx.URL(current)
                has_url_auth = bool(parsed_url.username or parsed_url.password)
                clean_url = parsed_url.copy_with(username=None, password=None) if has_url_auth else parsed_url
                req = httpx.Request(
                    "GET",
                    clean_url,
                    headers={"user-agent": _core.USER_AGENT},
                    extensions={"timeout": httpx.Timeout(timeout).as_dict()},
                )
                url_auth: httpx.Auth = (
                    httpx.BasicAuth(parsed_url.username, parsed_url.password) if has_url_auth else httpx.Auth()
                )
                response = await self.client.send(req, auth=url_auth, follow_redirects=False, stream=True)
            except httpx.TimeoutException:
                failure = IsentError("timeout", f"Downloading the attachment {shown} took over {timeout:g} s.")
                break
            except Exception:
                failure = IsentError("invalid_attachment", f"Could not fetch the attachment {shown}.")
                break
            own_error: IsentError | None = None
            result: dict[str, str] | None = None
            next_hop: str | None = None
            status_code = 0
            location: str | None = None
            is_success = False
            declared = ""
            content_type: str | None = None
            try:
                try:
                    raw_status = response.status_code
                    if type(raw_status) is not int or not (100 <= raw_status <= 999):
                        raise ValueError("invalid HTTP status code")
                    status_code = raw_status
                    raw_location = response.headers.get("location")
                    location = None if raw_location is None else "".join([str(raw_location)])
                    is_success = 200 <= status_code <= 299
                    raw_declared = response.headers.get("content-length", "")
                    declared = "" if raw_declared is None else "".join([str(raw_declared)])
                    raw_content_type = response.headers.get("content-type")
                    content_type = None if raw_content_type is None else "".join([str(raw_content_type)])
                except httpx.TimeoutException:
                    own_error = IsentError("timeout", f"Downloading the attachment {shown} took over {timeout:g} s.")
                except Exception:
                    own_error = IsentError("invalid_attachment", f"Could not fetch the attachment {shown}.")
                if own_error is None:
                    try:
                        next_hop = _attachments.redirect_target(url, current, status_code, location, hops)
                        if next_hop is None:
                            if not is_success:
                                own_error = IsentError(
                                    "invalid_attachment",
                                    f"Could not fetch the attachment {shown}: HTTP {status_code}.",
                                )
                            else:
                                _attachments.check_declared_length(url, declared)
                    except IsentError as err:
                        own_error = err
                if own_error is None and next_hop is None:
                    content = bytearray()
                    try:
                        async for chunk in response.aiter_bytes():
                            content += bytes(chunk)
                            if len(content) > _attachments.MAX_ATTACHMENT_BYTES:
                                own_error = _attachments.too_large(url)
                                break
                    except httpx.TimeoutException:
                        own_error = IsentError(
                            "timeout", f"Downloading the attachment {shown} took over {timeout:g} s."
                        )
                    except Exception:
                        own_error = IsentError("invalid_attachment", f"Could not fetch the attachment {shown}.")
                    if own_error is None:
                        try:
                            result = _attachments.downloaded(normalized_attachment, url, bytes(content), content_type)
                        except IsentError as err:
                            own_error = err
            finally:
                try:
                    await response.aclose()
                except httpx.TimeoutException:
                    if own_error is None:
                        own_error = IsentError(
                            "timeout", f"Downloading the attachment {shown} took over {timeout:g} s."
                        )
                except Exception:
                    if own_error is None:
                        own_error = IsentError("invalid_attachment", f"Could not fetch the attachment {shown}.")
            if own_error is not None:
                failure = own_error
                break
            if next_hop is not None:
                current = next_hop
                continue
            assert result is not None
            return result
        if failure is not None:
            raise failure from None
        raise AssertionError("unreachable: redirect_target raises past MAX_REDIRECTS")  # pragma: no cover


class AsyncResource:
    def __init__(self, http: AsyncHttp) -> None:
        self._http = http
