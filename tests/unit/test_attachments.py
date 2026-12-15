from __future__ import annotations

import asyncio
import io
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest

from isent import AsyncIsent, Attachment, Isent, IsentError

from .conftest import Stub, json_response

SEND = {"from_": "Acme <billing@mail.acme.com>", "to": "amira@example.com", "subject": "Invoice", "text": "Attached."}


class TestHelpers:
    def test_from_path_reads_the_file_and_names_it_after_it(self, tmp_path: Path) -> None:
        path = tmp_path / "invoice.pdf"
        path.write_bytes(b"%PDF-1")
        assert Attachment.from_path(path) == {"filename": "invoice.pdf", "content": "JVBERi0x"}
        assert Attachment.from_path(str(path), filename="a.pdf", content_type="application/pdf") == {
            "filename": "a.pdf",
            "content": "JVBERi0x",
            "content_type": "application/pdf",
        }

    def test_from_path_fails_as_invalid_attachment(self, tmp_path: Path) -> None:
        with pytest.raises(IsentError) as error:
            Attachment.from_path(tmp_path / "missing.pdf")
        assert error.value.name == "invalid_attachment"
        assert "missing.pdf" in error.value.message

    def test_from_bytes(self) -> None:
        assert Attachment.from_bytes(b"a,b\n", "usage.csv", content_type="text/csv") == {
            "filename": "usage.csv",
            "content": "YSxiCg==",
            "content_type": "text/csv",
        }
        assert Attachment.from_bytes(bytearray(b"hi"), "x.txt")["content"] == "aGk="
        assert Attachment.from_bytes(memoryview(b"hi"), "x.txt")["content"] == "aGk="

    def test_from_file_reads_a_binary_stream(self, tmp_path: Path) -> None:
        path = tmp_path / "logo.png"
        path.write_bytes(b"\x89PNG")
        with path.open("rb") as file:
            assert Attachment.from_file(file) == {"filename": "logo.png", "content": "iVBORw=="}
        assert Attachment.from_file(io.BytesIO(b"hi"), filename="hi.txt") == {"filename": "hi.txt", "content": "aGk="}

    def test_from_file_needs_bytes_and_a_name(self, tmp_path: Path) -> None:
        with pytest.raises(IsentError, match="binary mode"):
            Attachment.from_file(io.StringIO("text"), filename="a.txt")  # type: ignore[arg-type]
        with pytest.raises(IsentError, match="filename"):
            Attachment.from_file(io.BytesIO(b"hi"))
        closed = io.BytesIO(b"hi")
        closed.close()
        with pytest.raises(IsentError, match="invalid_attachment"):
            Attachment.from_file(closed, filename="a.txt")

    def test_is_a_namespace(self) -> None:
        with pytest.raises(TypeError):
            Attachment()

    def test_owned_attachments_redact_signed_urls_final_segment_tokens_and_content_in_debug_output(self) -> None:
        import json
        import pprint

        from isent._attachments import downloaded

        final_tok_url = "https://user:pass@files.example.com/dl/tok_final_segment?X-Amz-Signature=secret_sig#frag"
        url_att = Attachment.from_url(final_tok_url)
        assert url_att["url"] == final_tok_url
        for dbg in (repr(url_att), str(url_att), pprint.pformat(url_att)):
            assert "https://files.example.com" in dbg
            for secret in ("tok_final_segment", "secret_sig", "user:pass", "#frag"):
                assert secret not in dbg

        for candidate in (
            url_att,
            Attachment.from_url(final_tok_url, filename=""),
            {"url": final_tok_url},
            {"url": final_tok_url, "filename": ""},
        ):
            resolved_att = downloaded(candidate, final_tok_url, b"secret_pdf_bytes", "application/pdf")
            assert resolved_att["filename"] == "tok_final_segment"
            for dbg in (repr(resolved_att), str(resolved_att), pprint.pformat(resolved_att)):
                assert "[from-url]" in dbg
                assert "base64 chars>" in dbg
                for secret in ("tok_final_segment", "secret_sig", "secret_pdf_bytes", resolved_att["content"]):
                    assert secret not in dbg
            assert json.loads(json.dumps(resolved_att))["filename"] == "tok_final_segment"

        bytes_att = Attachment.from_bytes(b"top_secret_bytes", "secret.txt")
        for dbg in (repr(bytes_att), str(bytes_att), pprint.pformat(bytes_att)):
            assert "<24 base64 chars>" in dbg
            assert "top_secret_bytes" not in dbg
            assert bytes_att["content"] not in dbg


class TestSend:
    def test_inline_ids_survive_every_attachment_source(self, client: Isent, stub: Stub, tmp_path: Path) -> None:
        path = tmp_path / "a.png"
        path.write_bytes(b"a")
        stub.queue(httpx.Response(200, content=b"d", headers={"content-type": "image/png"}), json_response())
        client.emails.send(
            **SEND,  # type: ignore[arg-type]
            html='<img src="cid:logo@example.com">',
            attachments=[
                Attachment.from_path(path, content_id="a"),
                Attachment.from_bytes(b"b", "b.png", content_type="image/png", content_id="logo@example.com"),
                Attachment.from_file(io.BytesIO(b"c"), filename="c.png", content_id="c"),
                Attachment.from_url("https://files.example.com/d.png", content_id="d"),
                {"filename": "e.png", "content": "ZQ==", "content_id": "e"},
                {"filename": "f.png", "content": b"f"},
            ],
        )
        assert stub.body()["html"] == '<img src="cid:logo@example.com">'
        assert stub.body()["attachments"] == [
            {"filename": "a.png", "content": "YQ==", "content_id": "a"},
            {"filename": "b.png", "content": "Yg==", "content_type": "image/png", "content_id": "logo@example.com"},
            {"filename": "c.png", "content": "Yw==", "content_id": "c"},
            {"filename": "d.png", "content": "ZA==", "content_type": "image/png", "content_id": "d"},
            {"filename": "e.png", "content": "ZQ==", "content_id": "e"},
            {"filename": "f.png", "content": "Zg=="},
        ]

    async def test_async_inline_url_id_stays_with_the_send(self, aclient: AsyncIsent, stub: Stub) -> None:
        stub.queue(httpx.Response(200, content=b"x"), json_response())
        await aclient.emails.send(
            **SEND,  # type: ignore[arg-type]
            html='<img src="cid:logo">',
            attachments=[{"url": "https://files.example.com/logo.png", "content_id": "logo"}],
        )
        assert stub.body()["attachments"] == [{"filename": "logo.png", "content": "eA==", "content_id": "logo"}]

    def test_encodes_every_kind_before_sending(self, client: Isent, stub: Stub, tmp_path: Path) -> None:
        path = tmp_path / "notes.txt"
        path.write_text("notes")
        stub.queue(
            httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf; charset=binary"}),
            json_response(body={"id": "em_1"}),
        )
        client.emails.send(
            **SEND,  # type: ignore[arg-type]
            attachments=[
                {"content": "aGVsbG8=", "filename": "hello.txt", "content_type": "text/plain"},
                {"content": b"hello", "filename": "raw.txt"},
                {"content": io.BytesIO(b"stream"), "filename": "stream.txt"},
                {"path": path},
                {"url": "https://files.example.com/r/Invoice%2012.pdf?sig=1"},
                Attachment.from_bytes(b"x", "x.bin"),
            ],
        )
        download, send = stub.requests
        assert str(download.url) == "https://files.example.com/r/Invoice%2012.pdf?sig=1"
        assert "authorization" not in download.headers
        assert stub.body()["attachments"] == [
            {"filename": "hello.txt", "content": "aGVsbG8=", "content_type": "text/plain"},
            {"filename": "raw.txt", "content": "aGVsbG8="},
            {"filename": "stream.txt", "content": "c3RyZWFt"},
            {"filename": "notes.txt", "content": "bm90ZXM="},
            {"filename": "Invoice 12.pdf", "content": "JVBERg==", "content_type": "application/pdf"},
            {"filename": "x.bin", "content": "eA=="},
        ]
        assert send.url.path == "/v1/emails"

    @pytest.mark.parametrize(
        ("attachment", "message"),
        [
            ({"filename": "a.txt"}, "exactly one of content, path and url"),
            ({"content": "x", "path": "y", "filename": "a"}, "exactly one of content, path and url"),
            ({"content": "aGk="}, "needs a filename"),
            ({"content": 42, "filename": "a"}, "not int"),
            ({"path": "/nope/missing.bin"}, "Could not read"),
            ({"url": "files/a.pdf"}, "not an absolute http(s) URL"),
            ({"url": "ftp://example.com/a.pdf"}, "not an absolute http(s) URL"),
            ("not a dict", "is a dict"),
        ],
    )
    def test_answers_invalid_attachment_without_sending(
        self, client: Isent, stub: Stub, attachment: object, message: str
    ) -> None:
        with pytest.raises(IsentError) as error:
            client.emails.send(**SEND, attachments=[attachment])  # type: ignore[arg-type,list-item]
        assert error.value.name == "invalid_attachment"
        assert message in error.value.message
        assert stub.requests == []

    def test_a_failed_download_is_invalid_attachment(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.Response(404), httpx.ConnectError("refused"))
        for _ in range(2):
            with pytest.raises(IsentError) as error:
                client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.pdf"}])  # type: ignore[arg-type]
            assert error.value.name == "invalid_attachment"
        assert len(stub.requests) == 2

    def test_a_hung_download_times_out_with_the_call_timeout_without_sending(self, client: Isent, stub: Stub) -> None:
        timeouts: list[object] = []

        def hang(request: httpx.Request) -> httpx.Response:
            timeouts.append(request.extensions["timeout"]["read"])
            raise httpx.ReadTimeout("slow", request=request)

        stub.queue(hang, hang)
        with pytest.raises(IsentError) as error:
            client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.pdf"}])  # type: ignore[arg-type]
        assert error.value.name == "timeout"
        assert "30 s" in error.value.message
        with pytest.raises(IsentError, match="timeout"):
            client.emails.send(
                **SEND,  # type: ignore[arg-type]
                attachments=[{"url": "https://files.example.com/a.pdf"}],
                request_options={"timeout": 2},
            )
        assert timeouts == [30.0, 2.0]
        assert len(stub.requests) == 2

    def test_follows_redirects_when_downloading(self, client: Isent, stub: Stub) -> None:
        stub.queue(
            httpx.Response(302, headers={"location": "https://cdn.example.com/b.txt"}),
            httpx.Response(200, content=b"b"),
            json_response(body={"id": "em_1"}),
        )
        client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.txt", "filename": "b.txt"}])  # type: ignore[arg-type]
        assert stub.body()["attachments"] == [{"filename": "b.txt", "content": "Yg=="}]

    def test_follows_redirects_to_http_and_https_only(self, client: Isent, stub: Stub) -> None:
        stub.queue(
            httpx.Response(301, headers={"location": "/b.txt"}),
            httpx.Response(302, headers={"location": "file:///etc/passwd"}),
        )
        with pytest.raises(IsentError) as error:
            client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.txt"}])  # type: ignore[arg-type]
        assert error.value.name == "invalid_attachment"
        assert "redirects to file:, which is not followed" in error.value.message
        assert [str(r.url) for r in stub.requests] == [
            "https://files.example.com/a.txt",
            "https://files.example.com/b.txt",
        ]

    def test_never_follows_https_to_http(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.Response(302, headers={"location": "http://files.example.com/a.txt"}))
        with pytest.raises(IsentError, match="redirects to http:"):
            client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.txt"}])  # type: ignore[arg-type]
        assert len(stub.requests) == 1

    def test_stops_after_ten_redirects(self, client: Isent, stub: Stub) -> None:
        stub.queue(*[httpx.Response(302, headers={"location": "/again"}) for _ in range(11)])
        with pytest.raises(IsentError, match="more than 10 redirects"):
            client.emails.send(**SEND, attachments=[{"url": "http://files.example.com/a.txt"}])  # type: ignore[arg-type]
        assert len(stub.requests) == 11

    def test_stops_reading_past_the_api_limit(self, client: Isent, stub: Stub) -> None:
        limit = 3 * 1024 * 1024
        pulled: list[int] = []

        def endless() -> Iterator[bytes]:
            while True:
                pulled.append(65_536)
                yield b"\0" * 65_536

        stub.queue(httpx.Response(200, content=endless()))
        with pytest.raises(IsentError) as error:
            client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/big.bin"}])  # type: ignore[arg-type]
        assert error.value.name == "invalid_attachment"
        assert error.value.message == (
            "The attachment https://files.example.com is larger than 3 MB, the API's limit for an email's attachments."
        )
        assert sum(pulled) <= limit + 65_536
        stub.queue(httpx.Response(200, content=b"x", headers={"content-length": str(limit + 1)}))
        with pytest.raises(IsentError, match="larger than 3 MB"):
            client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/big.bin"}])  # type: ignore[arg-type]
        stub.queue(httpx.Response(200, content=b"\0" * limit), json_response(body={"id": "em_1"}))
        client.emails.send(**SEND, attachments=[{"url": "https://files.example.com/ok.bin"}])  # type: ignore[arg-type]
        assert len(stub.requests) == 4

    async def test_async_follows_redirects_to_http_and_https_only(self, aclient: AsyncIsent, stub: Stub) -> None:
        stub.queue(
            httpx.Response(301, headers={"location": "/b.txt"}),
            httpx.Response(302, headers={"location": "file:///etc/passwd"}),
        )
        with pytest.raises(IsentError) as error:
            await aclient.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.txt"}])  # type: ignore[arg-type]
        assert error.value.name == "invalid_attachment"
        assert "redirects to file:, which is not followed" in error.value.message
        assert [str(r.url) for r in stub.requests] == [
            "https://files.example.com/a.txt",
            "https://files.example.com/b.txt",
        ]
        stub.queue(
            httpx.Response(302, headers={"location": "https://cdn.example.com/c.txt"}),
            httpx.Response(200, content=b"c"),
            json_response(body={"id": "em_1"}),
        )
        await aclient.emails.send(**SEND, attachments=[{"url": "http://files.example.com/c.txt"}])  # type: ignore[arg-type]
        assert str(stub.requests[3].url) == "https://cdn.example.com/c.txt"
        assert stub.body()["attachments"] == [{"filename": "c.txt", "content": "Yw=="}]

    async def test_async_stops_after_ten_redirects(self, aclient: AsyncIsent, stub: Stub) -> None:
        stub.queue(*[httpx.Response(302, headers={"location": "/again"}) for _ in range(11)])
        with pytest.raises(IsentError, match="more than 10 redirects"):
            await aclient.emails.send(**SEND, attachments=[{"url": "http://files.example.com/a.txt"}])  # type: ignore[arg-type]
        assert len(stub.requests) == 11

    async def test_async_stops_reading_past_the_api_limit(self, aclient: AsyncIsent, stub: Stub) -> None:
        async def endless() -> AsyncIterator[bytes]:
            while True:
                yield b"\0" * 65_536

        stub.queue(httpx.Response(200, content=endless()))
        with pytest.raises(IsentError, match="larger than 3 MB"):
            await aclient.emails.send(**SEND, attachments=[{"url": "https://files.example.com/big.bin"}])  # type: ignore[arg-type]

    async def test_async_downloads_with_the_async_client(self, aclient: AsyncIsent, stub: Stub) -> None:
        stub.queue(httpx.Response(200, content=b"pdf"), json_response(body={"id": "em_1"}))
        await aclient.emails.send(
            **SEND,  # type: ignore[arg-type]
            attachments=[{"url": "https://files.example.com/a.pdf"}, {"content": b"x", "filename": "x"}],
        )
        assert stub.body()["attachments"] == [
            {"filename": "a.pdf", "content": "cGRm"},
            {"filename": "x", "content": "eA=="},
        ]
        stub.queue(httpx.ReadTimeout("slow"), httpx.Response(500))
        for name in ("timeout", "invalid_attachment"):
            with pytest.raises(IsentError) as error:
                await aclient.emails.send(**SEND, attachments=[{"url": "https://files.example.com/a.pdf"}])  # type: ignore[arg-type]
            assert error.value.name == name

    def test_download_errors_strip_signed_query_userinfo_path_and_default_auth(self, stub: Stub) -> None:
        signed = "https://user:pass@files.example.com/dl/tok_path_secret/a.pdf?X-Amz-Signature=secret_sig#part"
        custom_http = httpx.Client(
            transport=httpx.MockTransport(stub.handle),
            params={"api_key": "default_query_secret"},
            headers={
                "Authorization": "Bearer other_secret",
                "Proxy-Authorization": "Basic abc",
                "X-Custom-Api-Key": "custom_header_secret",
            },
            cookies={"session": "cookie_secret"},
            auth=("basic_user", "basic_pass"),
            follow_redirects=False,
        )
        custom = Isent("is_test_key", http_client=custom_http)
        stub.queue(
            httpx.Response(403),
            httpx.ConnectError(f"boom for {signed}"),
            IsentError("network_error", f"transport leaked {signed}"),
            httpx.Response(302, headers={"location": "https://hop:pw@cdn.example.com/b.pdf?hop_sig=hop_secret#h"}),
            httpx.ConnectError("hop https://hop:pw@cdn.example.com/b.pdf?hop_sig=hop_secret#h failed"),
            httpx.ReadTimeout(f"timeout {signed}"),
            httpx.Response(302, headers={"location": "https://user:pass@[::1?sig=redirect_secret"}),
            httpx.Response(403),
        )
        for _ in range(4):
            with pytest.raises(IsentError) as error:
                custom.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
            assert error.value.name == "invalid_attachment"
            assert error.value.__cause__ is None
            assert error.value.__context__ is None
            assert "https://files.example.com" in error.value.message
            for secret in (
                "tok_path_secret",
                "/a.pdf",
                "secret_sig",
                "user:pass",
                "#part",
                "hop:pw",
                "hop_secret",
                "#h",
            ):
                assert secret not in error.value.message
        with pytest.raises(IsentError) as timeout_err:
            custom.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
        assert timeout_err.value.name == "timeout"
        assert timeout_err.value.__cause__ is None
        assert timeout_err.value.__context__ is None
        assert "secret_sig" not in timeout_err.value.message
        with pytest.raises(IsentError) as bad_redir:
            custom.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
        assert bad_redir.value.name == "invalid_attachment"
        assert bad_redir.value.__cause__ is None
        assert bad_redir.value.__context__ is None
        assert "redirect_secret" not in bad_redir.value.message
        for bad in (
            "ftp://user:pass@files.example.com/a.pdf?X-Amz-Signature=secret_sig#part",
            "https://user:pass@[::1?X-Amz-Signature=secret_sig#part",
        ):
            with pytest.raises(IsentError) as error:
                custom.emails.send(**SEND, attachments=[{"url": bad}])  # type: ignore[arg-type]
            assert "<invalid-url>" in error.value.message
            assert "files.example.com" not in error.value.message
            assert "user:pass" not in error.value.message
            assert "secret_sig" not in error.value.message
            assert error.value.__cause__ is None
            assert error.value.__context__ is None
        with pytest.raises(IsentError):
            custom.emails.send(**SEND, attachments=[{"url": "https://files.example.com/no-auth.pdf?sig=secret_sig"}])  # type: ignore[arg-type]
        assert "authorization" not in stub.requests[-1].headers
        assert "proxy-authorization" not in stub.requests[-1].headers
        assert "x-custom-api-key" not in stub.requests[-1].headers
        assert "cookie" not in stub.requests[-1].headers
        assert "default_query_secret" not in str(stub.requests[-1].url)
        assert "api_key" not in str(stub.requests[-1].url)
        custom_http.close()

    def test_download_response_close_and_accessor_errors_are_sanitized(self) -> None:
        signed = "https://user:pass@files.example.com/dl/tok_path_secret/a.pdf?X-Amz-Signature=secret_sig#part"

        class FailingCloseStream(httpx.SyncByteStream, httpx.AsyncByteStream):
            def __iter__(self):  # type: ignore[no-untyped-def]
                yield b"hello"

            async def __aiter__(self):  # type: ignore[no-untyped-def]
                yield b"hello"

            def close(self) -> None:
                raise RuntimeError(f"close leaked {signed}")

            async def aclose(self) -> None:
                raise RuntimeError(f"aclose leaked {signed}")

        base = "https://api.isent.test"
        sync_transport = httpx.MockTransport(lambda req: httpx.Response(200, stream=FailingCloseStream(), request=req))
        with Isent("is_test_123", base_url=base, http_client=httpx.Client(transport=sync_transport)) as sync_client:
            with pytest.raises(IsentError) as sync_err:
                sync_client.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
            assert sync_err.value.name == "invalid_attachment"
            assert sync_err.value.__cause__ is None
            assert sync_err.value.__context__ is None
            assert "secret_sig" not in sync_err.value.message
            assert "user:pass" not in sync_err.value.message

        async def run_async() -> None:
            async_transport = httpx.MockTransport(
                lambda req: httpx.Response(200, stream=FailingCloseStream(), request=req)
            )
            async with AsyncIsent(
                "is_test_123", base_url=base, http_client=httpx.AsyncClient(transport=async_transport)
            ) as async_client:
                with pytest.raises(IsentError) as async_err:
                    await async_client.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
                assert async_err.value.name == "invalid_attachment"
                assert async_err.value.__cause__ is None
                assert async_err.value.__context__ is None
                assert "secret_sig" not in async_err.value.message
                assert "user:pass" not in async_err.value.message

        asyncio.run(run_async())

        class PoisonHeaders:
            def get(self, _name: str, _default: object = None) -> object:
                class BadValue:
                    def __str__(self) -> str:
                        raise IsentError("invalid_attachment", f"header leaked {signed}")

                return BadValue()

        class PoisonResponse:
            status_code = 200
            is_success = True
            headers = PoisonHeaders()

            def iter_bytes(self):  # type: ignore[no-untyped-def]
                yield b"ok"

            def close(self) -> None:
                return None

        class PoisonClient(httpx.Client):
            def send(self, *args: object, **kwargs: object) -> httpx.Response:  # type: ignore[override]
                return PoisonResponse()  # type: ignore[return-value]

        with Isent("is_test_123", base_url=base, http_client=PoisonClient()) as poison_client:
            with pytest.raises(IsentError) as poison_err:
                poison_client.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
            assert poison_err.value.name == "invalid_attachment"
            assert poison_err.value.__cause__ is None
            assert poison_err.value.__context__ is None
            assert "secret_sig" not in poison_err.value.message
            assert "user:pass" not in poison_err.value.message

        for bad_len, expected_msg in (
            ("²", "Could not fetch the attachment https://files.example.com."),
            ("not-a-number", "Could not fetch the attachment https://files.example.com."),
            ("9" * 6000, "larger than 3 MB"),
        ):
            len_transport = httpx.MockTransport(
                lambda req, header_val=bad_len: httpx.Response(
                    200, content=b"ok", headers={"content-length": header_val}, request=req
                )
            )
            with Isent("is_test_123", base_url=base, http_client=httpx.Client(transport=len_transport)) as len_client:
                with pytest.raises(IsentError) as len_err:
                    len_client.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
                assert len_err.value.name == "invalid_attachment"
                assert expected_msg in len_err.value.message
                assert "secret_sig" not in len_err.value.message

        for bad_status in ("500 ?sig=secret_sig", True, 99, 1000):

            class BadStatusResponse:
                status_code = bad_status
                is_success = True
                headers = httpx.Headers()

                def iter_bytes(self):  # type: ignore[no-untyped-def]
                    yield b"ok"

                def close(self) -> None:
                    return None

            class BadStatusClient(httpx.Client):
                def send(self, *args: object, **kwargs: object) -> httpx.Response:  # type: ignore[override]
                    return BadStatusResponse()  # type: ignore[return-value]

            with Isent("is_test_123", base_url=base, http_client=BadStatusClient()) as bad_status_client:
                with pytest.raises(IsentError) as status_err:
                    bad_status_client.emails.send(**SEND, attachments=[{"url": signed}])  # type: ignore[arg-type]
                assert status_err.value.message == "Could not fetch the attachment https://files.example.com."

    def test_smoke_mailbox_conformance_vectors(self) -> None:
        import importlib.util
        import json

        sdk_root = Path(__file__).resolve().parents[2]
        spec = importlib.util.spec_from_file_location("isent_smoke_script", sdk_root / "scripts" / "smoke.py")
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        vectors = json.loads((sdk_root / "tests" / "contract" / "smoke-mailbox-vectors.json").read_text())
        for entry in vectors:
            assert module.extract_mailbox(entry["input"]) == entry["expected"], entry["input"]
        list_vectors = json.loads((sdk_root / "tests" / "contract" / "smoke-recipient-list-vectors.json").read_text())
        assert len(list_vectors) >= 10
        for entry in list_vectors:
            assert module.has_expected_recipient(entry["recipients"], entry["to"]) is entry["expected"], entry
        assert not module.has_expected_recipient(["smoke@example.com", 123], "smoke@example.com")
        assert not module.has_expected_recipient([123, "smoke@example.com"], "smoke@example.com")
        assert not module.has_expected_recipient([None, "smoke@example.com"], "smoke@example.com")
        assert not module.has_expected_recipient(["smoke@example.com", None], "smoke@example.com")
        assert not module.has_expected_recipient("smoke@example.com", "smoke@example.com")

        # Long valid bare mailboxes and long non-angle atom runs execute in linear O(n) time without regex backtracking.
        import time

        long_local = ("a" * 64) + "." + ("b" * 64) + "." + ("c" * 64)
        long_bare = f"{long_local}@Mail.Example.com"
        t0 = time.perf_counter()
        assert module.extract_mailbox(long_bare) == f"{long_local}@mail.example.com"
        assert module.extract_mailbox("a" * 2048) == ""
        assert module.has_expected_recipient([long_bare], long_bare)
        assert (time.perf_counter() - t0) < 0.25
