from __future__ import annotations

import httpx
import pytest

from isent import AsyncIsent, Isent, IsentError, ReceivedEmail, ReceivedEmailAttachment

from .conftest import Stub, api_error, json_response


def test_iterate_preserves_filters_across_pages(client: Isent, stub: Stub) -> None:
    stub.queue(
        json_response(
            body={"object": "list", "data": [{"id": "em_1", "from": "customer@example.com"}], "has_more": True}
        ),
        json_response(body={"object": "list", "data": [{"id": "em_2"}], "has_more": False}),
    )
    filters = {"recipient": "sales+uk@example.com", "query": "A & B", "domain_id": "dom_1"}
    messages = list(client.received_emails.iterate(limit=1, **filters))
    assert [item.id for item in messages] == ["em_1", "em_2"]
    assert isinstance(messages[0], ReceivedEmail)
    assert messages[0].from_ == "customer@example.com"
    assert [dict(r.url.params) for r in stub.requests] == [
        {**filters, "limit": "1"},
        {**filters, "limit": "1", "after": "em_1"},
    ]


async def test_received_email_content_and_metadata(aclient: AsyncIsent, stub: Stub) -> None:
    raw = {
        "id": "em_1",
        "direction": "inbound",
        "text": "private reply",
        "html": None,
        "headers": {"X-Case": "header value"},
        "reply_to": ["support@example.com"],
        "attachments": [
            {"id": "att_1", "size": 4, "content_type": "text/plain", "available": True, "disposition": "attachment"},
            {"id": None, "available": False, "disposition": None},
        ],
    }
    stub.queue(json_response(body=raw))
    message = await aclient.received_emails.get("a/b?")
    assert stub.last.url.raw_path == b"/v1/received-emails/a%2Fb%3F"
    assert message.text == "private reply"
    assert message.headers == {"X-Case": "header value"}
    first, unavailable = message.attachments
    assert isinstance(first, ReceivedEmailAttachment)
    assert first.content_type == "text/plain"
    assert unavailable.id is None
    assert not unavailable.available
    assert message.to_dict() == raw
    assert "private reply" not in repr(message)
    assert "header value" not in repr(message)


@pytest.mark.parametrize("data", [b"\x00\xff\x80test\x00", b"", b'{"name":"not_found"}'])
def test_download_preserves_bytes_and_metadata(client: Isent, stub: Stub, data: bytes) -> None:
    headers = {"content-type": "application/octet-stream", "x-request-id": "req_1"}
    stub.queue(httpx.Response(200, content=data, headers=headers))
    result = client.received_emails.attachments.download("em /", "att#?/")
    assert stub.last.url.raw_path == b"/v1/received-emails/em%20%2F/attachments/att%23%3F%2F"
    assert stub.last.headers["accept"] == "application/octet-stream"
    assert result.content == data
    assert repr(data) not in repr(result)
    assert result.last_response is not None
    assert result.last_response.request_id == "req_1"


async def test_download_retries_transient_errors(aclient: AsyncIsent, stub: Stub) -> None:
    stub.queue(api_error(503, "internal_server_error"), httpx.Response(200, content=b"\x00\xfe"))
    result = await aclient.received_emails.attachments.download("em_1", "att_1")
    assert len(stub.requests) == 2
    assert result.content == b"\x00\xfe"


async def test_missing_attachment_is_a_json_api_error(aclient: AsyncIsent, stub: Stub) -> None:
    stub.queue(api_error(404, "not_found", headers={"x-request-id": "req_2"}))
    with pytest.raises(IsentError) as exc:
        await aclient.received_emails.attachments.download("em_1", "att_1")
    assert exc.value.name == "not_found"
    assert exc.value.status_code == 404
    assert exc.value.request_id == "req_2"
    assert len(stub.requests) == 1
