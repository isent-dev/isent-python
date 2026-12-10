from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from isent import API_ERROR_NAMES, AsyncIsent, Isent, IsentError, __version__, _core
from isent._core import backoff_delay, encode_path, parse_retry_after, uuid7

from .conftest import Stub, api_error, json_response

SEND = {"from_": "Acme <hello@mail.acme.com>", "to": "amira@example.com", "subject": "Hi", "text": "Hi"}


def make(stub: Stub, **options: object) -> Isent:
    http = httpx.Client(transport=httpx.MockTransport(stub.handle))
    return Isent("is_test_unit", base_url="https://api.test/v1", http_client=http, **options)  # type: ignore[arg-type]


class TestRequestBuilding:
    def test_sends_the_key_user_agent_accept_and_json_headers(self, client: Isent, stub: Stub) -> None:
        client.domains.create(name="mail.acme.com")
        headers = stub.last.headers
        assert headers["authorization"] == "Bearer is_test_unit"
        assert headers["user-agent"] == f"isent-python/{__version__}"
        assert headers["accept"] == "application/json"
        assert headers["content-type"] == "application/json"
        assert stub.last.url == "https://api.test/v1/domains"

    def test_client_and_call_headers_never_replace_the_key(self, stub: Stub) -> None:
        isent = make(stub, headers={"X-Team": "a", "Authorization": "Bearer nope"})
        isent.domains.list(request_options={"headers": {"x-call": "b", "AUTHORIZATION": "Bearer nope"}})
        headers = stub.last.headers
        assert headers["x-team"] == "a"
        assert headers["x-call"] == "b"
        assert headers.get_list("authorization") == ["Bearer is_test_unit"]

    def test_leaves_out_query_parameters_that_are_none(self, client: Isent, stub: Stub) -> None:
        client.contacts.list(search=None, limit=3)
        assert str(stub.last.url) == "https://api.test/v1/contacts?limit=3"

    def test_encodes_query_values(self, client: Isent, stub: Stub) -> None:
        client.contacts.list(search="amira k&co")
        assert stub.last.url.params["search"] == "amira k&co"

    def test_leaves_out_optional_body_fields_and_keeps_explicit_nulls(self, client: Isent, stub: Stub) -> None:
        client.contacts.update("con_1", last_name=None, unsubscribed=None)
        assert stub.body() == {"last_name": None}

    def test_sends_dates_as_iso_8601_taking_naive_ones_as_utc(self, client: Isent, stub: Stub) -> None:
        client.emails.update("em_1", scheduled_at=datetime(2030, 1, 1, 9, 30))
        assert stub.body() == {"scheduled_at": "2030-01-01T09:30:00+00:00"}
        client.broadcasts.send("bc_1", scheduled_at=datetime(2030, 1, 1, 9, tzinfo=timezone(timedelta(hours=2))))
        assert stub.body() == {"scheduled_at": "2030-01-01T09:00:00+02:00"}

    def test_sends_an_empty_object_to_send_a_broadcast_now(self, client: Isent, stub: Stub) -> None:
        client.broadcasts.send("bc_1")
        assert stub.body() == {}

    def test_keeps_the_keys_of_free_form_maps(self, client: Isent, stub: Stub) -> None:
        client.emails.send(
            to="amira@example.com",
            headers={"X-Entity-Ref-ID": "42"},
            template={"id": "welcome", "variables": {"first_name": "Amira", "orderTotal": 12}},
        )
        assert stub.body() == {
            "to": ["amira@example.com"],
            "headers": {"X-Entity-Ref-ID": "42"},
            "template": {"id": "welcome", "variables": {"first_name": "Amira", "orderTotal": 12}},
        }
        client.events.send(event="order.paid", payload={"order_id": "o_1", "lineItems": [{"sku_code": "a"}]})
        assert stub.body()["payload"] == {"order_id": "o_1", "lineItems": [{"sku_code": "a"}]}

    def test_sends_non_ascii_text_as_utf8(self, client: Isent, stub: Stub) -> None:
        client.emails.send(**{**SEND, "subject": "Grüße 👋"})  # type: ignore[arg-type]
        assert "Grüße 👋".encode() in stub.last.content

    def test_escapes_path_parameters_but_keeps_at_and_plus(self, client: Isent, stub: Stub) -> None:
        client.contacts.get("a/b c?d#e")
        assert stub.last.url.raw_path == b"/v1/contacts/a%2Fb%20c%3Fd%23e"
        client.suppressions.delete("zoe+1@example.com")
        assert stub.last.url.raw_path == b"/v1/suppressions/zoe+1@example.com"

    def test_rejects_an_empty_path_parameter(self, client: Isent, stub: Stub) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            client.domains.get("")
        assert stub.requests == []

    @pytest.mark.parametrize("segment", [".", ".."])
    def test_rejects_dot_path_parameters(self, client: Isent, stub: Stub, segment: str) -> None:
        for call in (
            lambda: client.emails.get(segment),
            lambda: client.domains.delete(segment),
            lambda: client.webhooks.deliveries.replay("wh_1", segment),
            lambda: client.suppressions.delete(segment),
        ):
            with pytest.raises(ValueError, match="other than"):
                call()
        assert stub.requests == []

    async def test_rejects_dot_path_parameters_async(self, aclient: AsyncIsent, stub: Stub) -> None:
        with pytest.raises(ValueError, match="other than"):
            await aclient.emails.get("..")
        assert stub.requests == []

    def test_sends_other_ids_with_dots(self, client: Isent, stub: Stub) -> None:
        client.emails.get("...")
        assert stub.last.url.raw_path == b"/v1/emails/..."
        client.emails.get("../x")
        assert stub.last.url.raw_path == b"/v1/emails/..%2Fx"

    def test_never_follows_a_redirect(self, stub: Stub) -> None:
        stub.queue(httpx.Response(307, headers={"location": "https://elsewhere.example.com/v1/domains/dom_1"}))
        # Even a caller's client that follows redirects by default.
        with httpx.Client(transport=httpx.MockTransport(stub.handle), follow_redirects=True) as http:
            isent = Isent("is_test_unit", base_url="https://api.test/v1", http_client=http, max_retries=2)
            with pytest.raises(IsentError) as error:
                isent.domains.get("dom_1")
        assert error.value.name == "unknown_error"
        assert error.value.status_code == 307
        assert [str(r.url) for r in stub.requests] == ["https://api.test/v1/domains/dom_1"]

    async def test_never_follows_a_redirect_async(self, stub: Stub) -> None:
        stub.queue(httpx.Response(302, headers={"location": "https://elsewhere.example.com/"}))
        async with httpx.AsyncClient(transport=httpx.MockTransport(stub.handle), follow_redirects=True) as http:
            isent = AsyncIsent("is_test_unit", base_url="https://api.test/v1", http_client=http)
            with pytest.raises(IsentError) as error:
                await isent.domains.get("dom_1")
        assert error.value.status_code == 302
        assert len(stub.requests) == 1

    def test_batch_accepts_from_underscore_and_tuples(self, client: Isent, stub: Stub) -> None:
        client.emails.batch([{"from_": "a@acme.com", "to": ("b@example.com",), "text": "Hi"}])  # type: ignore[typeddict-unknown-key]
        assert stub.body() == [{"from": "a@acme.com", "to": ["b@example.com"], "text": "Hi"}]

    def test_sends_one_address_per_recipient_field_as_a_list(self, client: Isent, stub: Stub) -> None:
        one = {"to": "a@example.com", "cc": "b@example.com", "bcc": "c@example.com", "reply_to": "d@example.com"}
        listed = {key: [value] for key, value in one.items()}
        client.emails.send(**one, text="Hi")
        assert stub.body() == {**listed, "text": "Hi"}
        client.emails.batch([{**one, "text": "Hi"}, {"to": ["e@example.com"], "reply_to": "f@example.com"}])  # type: ignore[typeddict-item]
        assert stub.body() == [{**listed, "text": "Hi"}, {"to": ["e@example.com"], "reply_to": ["f@example.com"]}]

    async def test_sends_one_address_as_a_list_async(self, aclient: AsyncIsent, stub: Stub) -> None:
        await aclient.emails.send(to="a@example.com", reply_to="b@example.com", text="Hi")
        assert stub.body() == {"to": ["a@example.com"], "reply_to": ["b@example.com"], "text": "Hi"}
        await aclient.emails.batch([{"to": "a@example.com", "cc": "c@example.com", "text": "Hi"}])
        assert stub.body() == [{"to": ["a@example.com"], "cc": ["c@example.com"], "text": "Hi"}]

    @pytest.mark.parametrize(
        "extra", [{"attachments": [{"filename": "a.txt", "content": "aGk="}]}, {"scheduled_at": "in 1 hour"}]
    )
    def test_batch_refuses_attachments_and_scheduling_before_sending(
        self, client: Isent, stub: Stub, extra: dict[str, object]
    ) -> None:
        with pytest.raises(ValueError, match=r"emails\.batch takes no"):
            client.emails.batch([{"to": "a@example.com", "text": "Hi"}, {"to": "b@example.com", "text": "Hi", **extra}])  # type: ignore[list-item]
        assert stub.requests == []

    async def test_batch_refuses_attachments_async(self, aclient: AsyncIsent, stub: Stub) -> None:
        with pytest.raises(ValueError, match="scheduled_at"):
            await aclient.emails.batch([{"to": "a@example.com", "text": "Hi", "scheduled_at": "in 1 hour"}])  # type: ignore[typeddict-unknown-key]
        assert stub.requests == []


class TestIdempotency:
    @pytest.mark.parametrize("call", ["send", "batch", "event"])
    def test_generates_a_uuid_v7_for_the_three_idempotent_operations(
        self, client: Isent, stub: Stub, call: str
    ) -> None:
        if call == "send":
            client.emails.send(**SEND)  # type: ignore[arg-type]
        elif call == "batch":
            client.emails.batch([{"to": "a@example.com", "template": {"id": "t"}}])
        else:
            client.events.send(event="signed_up", email="a@example.com")
        key = stub.last.headers["idempotency-key"]
        assert uuid.UUID(key).version == 7

    def test_uses_the_callers_key_from_the_argument_or_a_header(self, client: Isent, stub: Stub) -> None:
        client.emails.send(**SEND, idempotency_key="order-42")  # type: ignore[arg-type]
        assert stub.last.headers["idempotency-key"] == "order-42"
        client.emails.send(**SEND, request_options={"headers": {"Idempotency-Key": "order-43"}})  # type: ignore[arg-type]
        assert stub.last.headers.get_list("idempotency-key") == ["order-43"]

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_a_blank_key_counts_as_none(self, client: Isent, stub: Stub, blank: str) -> None:
        stub.queue(api_error(503), json_response(body={"id": "em_1"}))
        client.emails.send(**SEND, idempotency_key=blank, request_options={"headers": {"idempotency-key": blank}})  # type: ignore[arg-type]
        keys = [r.headers.get_list("idempotency-key") for r in stub.requests]
        assert len(keys) == 2
        assert keys[0] == keys[1]
        assert uuid.UUID(keys[0][0]).version == 7

    def test_sends_no_key_on_other_operations(self, client: Isent, stub: Stub) -> None:
        client.domains.create(name="mail.acme.com")
        client.broadcasts.send("bc_1")
        assert all("idempotency-key" not in r.headers for r in stub.requests)

    @pytest.mark.parametrize("call", ["send", "batch", "event"])
    def test_ignores_a_client_wide_key_on_the_idempotent_operations(self, stub: Stub, call: str) -> None:
        # A fixed key on the client would make every later send a replay of the first: only a per-call key counts.
        isent = make(stub, headers={"Idempotency-Key": "client-wide"})

        def run(**kwargs: object) -> None:
            if call == "send":
                isent.emails.send(**SEND, **kwargs)  # type: ignore[arg-type]
            elif call == "batch":
                isent.emails.batch([{"to": "a@example.com", "template": {"id": "t"}}], **kwargs)  # type: ignore[arg-type]
            else:
                isent.events.send(event="signed_up", email="a@example.com", **kwargs)  # type: ignore[arg-type]

        run()
        run()
        first, second = (r.headers.get_list("idempotency-key") for r in stub.requests)
        assert len(first) == len(second) == 1
        assert uuid.UUID(first[0]).version == 7
        assert first != second
        run(request_options={"headers": {"Idempotency-Key": "per-call-header"}})
        assert stub.last.headers.get_list("idempotency-key") == ["per-call-header"]
        run(idempotency_key="per-call-option")
        assert stub.last.headers.get_list("idempotency-key") == ["per-call-option"]
        run(idempotency_key=" ", request_options={"headers": {"Idempotency-Key": ""}})
        generated = stub.last.headers.get_list("idempotency-key")
        assert len(generated) == 1
        assert uuid.UUID(generated[0]).version == 7

    @pytest.mark.parametrize("call", ["contacts.create", "domains.list"])
    def test_other_operations_send_no_key_from_the_client_or_the_call(self, stub: Stub, call: str) -> None:
        isent = make(stub, headers={"Idempotency-Key": "client-wide"})
        if call == "contacts.create":
            isent.contacts.create(email="a@example.com")
            isent.contacts.create(email="a@example.com", request_options={"headers": {"Idempotency-Key": "per-call"}})
        else:
            isent.domains.list()
            isent.domains.list(request_options={"headers": {"Idempotency-Key": "per-call"}})
        assert [r.headers.get_list("idempotency-key") for r in stub.requests] == [[], []]

    async def test_other_operations_send_no_key_from_the_client_async(self, stub: Stub) -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(stub.handle)) as http:
            isent = AsyncIsent(
                "is_test_unit", base_url="https://api.test/v1", http_client=http, headers={"Idempotency-Key": "x"}
            )
            await isent.contacts.create(email="a@example.com")
            await isent.emails.send(**SEND)  # type: ignore[arg-type]
        first, second = (r.headers.get_list("idempotency-key") for r in stub.requests)
        assert first == []
        assert len(second) == 1
        assert uuid.UUID(second[0]).version == 7

    def test_keeps_the_key_across_retries_and_shows_the_replay_header(self, client: Isent, stub: Stub) -> None:
        stub.queue(
            api_error(500, "internal_server_error"),
            httpx.ConnectError("reset"),
            json_response(body={"id": "em_1"}, headers={"idempotent-replayed": "true"}),
        )
        sent = client.emails.send(**SEND)  # type: ignore[arg-type]
        assert len({r.headers["idempotency-key"] for r in stub.requests}) == 1
        assert len(stub.requests) == 3
        assert sent.id == "em_1"
        assert sent.last_response is not None
        assert sent.last_response.idempotent_replayed is True

    def test_uuid7_encodes_the_time_in_the_first_48_bits(self) -> None:
        value = uuid7(1_764_720_000_123)
        assert int(value.replace("-", "")[:12], 16) == 1_764_720_000_123
        assert uuid.UUID(value).version == 7
        assert uuid.UUID(value).variant == uuid.RFC_4122
        assert uuid7() != uuid7()


class TestRetries:
    def test_retries_a_get_on_5xx_then_succeeds(self, client: Isent, stub: Stub, sleeps: list[float]) -> None:
        stub.queue(api_error(502), api_error(503), json_response())
        client.domains.list()
        assert len(stub.requests) == 3
        assert len(sleeps) == 2

    def test_retries_a_get_on_network_errors_and_timeouts(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), json_response())
        client.domains.list()
        assert len(stub.requests) == 3

    def test_does_not_retry_a_post_without_an_idempotency_key(self, client: Isent, stub: Stub) -> None:
        stub.queue(api_error(503))
        with pytest.raises(IsentError) as error:
            client.domains.create(name="mail.acme.com")
        assert error.value.status_code == 503
        assert len(stub.requests) == 1
        stub.queue(httpx.ConnectError("refused"))
        with pytest.raises(IsentError, match="network_error"):
            client.domains.verify("dom_1")
        assert len(stub.requests) == 2

    @pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 413, 422, 501])
    def test_does_not_retry_4xx_or_501(self, client: Isent, stub: Stub, status: int) -> None:
        stub.queue(api_error(status))
        with pytest.raises(IsentError):
            client.domains.list()
        assert len(stub.requests) == 1

    def test_stops_after_max_retries_and_raises_the_last_error(self, client: Isent, stub: Stub) -> None:
        stub.queue(api_error(500, "a"), api_error(500, "b"), api_error(500, "c"))
        with pytest.raises(IsentError) as error:
            client.domains.list()
        assert error.value.name == "c"
        assert len(stub.requests) == 3

    def test_max_retries_per_client_and_per_call(self, stub: Stub) -> None:
        isent = make(stub, max_retries=0)
        stub.queue(api_error(500))
        with pytest.raises(IsentError):
            isent.domains.list()
        assert len(stub.requests) == 1
        stub.queue(api_error(500), json_response())
        isent.domains.list(request_options={"max_retries": 1})
        assert len(stub.requests) == 3

    def test_waits_retry_after_seconds_on_429(self, client: Isent, stub: Stub, sleeps: list[float]) -> None:
        stub.queue(api_error(429, "rate_limit_exceeded", {"retry-after": "3"}), json_response())
        client.domains.list()
        assert sleeps == [3.0]

    def test_waits_until_a_retry_after_http_date(self, client: Isent, stub: Stub, sleeps: list[float]) -> None:
        date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=20), usegmt=True)
        stub.queue(api_error(503, headers={"retry-after": date}), json_response())
        client.domains.list()
        assert 18 <= sleeps[0] <= 20

    def test_does_not_wait_for_a_retry_after_over_60_seconds(
        self, client: Isent, stub: Stub, sleeps: list[float]
    ) -> None:
        stub.queue(api_error(429, "rate_limit_exceeded", {"retry-after": "61"}))
        with pytest.raises(IsentError) as error:
            client.domains.list()
        assert error.value.name == "rate_limit_exceeded"
        assert error.value.headers is not None
        assert error.value.headers["retry-after"] == "61"
        assert sleeps == []
        assert len(stub.requests) == 1

    def test_backs_off_with_full_jitter_capped_at_8_seconds(
        self, client: Isent, stub: Stub, sleeps: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(_core.random, "random", lambda: 1.0)
        stub.queue(api_error(500), api_error(500), json_response())
        client.domains.list()
        assert sleeps == [0.5, 1.0]
        assert [backoff_delay(n, lambda: 1.0) for n in range(6)] == [0.5, 1, 2, 4, 8, 8]
        assert backoff_delay(3, lambda: 0.0) == 0
        assert backoff_delay(3, lambda: 0.5) == 2

    def test_parses_retry_after(self) -> None:
        now = 1_764_720_000.0
        assert parse_retry_after(None) is None
        assert parse_retry_after(" ") is None
        assert parse_retry_after("0") == 0
        assert parse_retry_after("1.5") == 1.5
        assert parse_retry_after(" 7 ") == 7
        assert parse_retry_after("Wed, 03 Dec 2025 00:00:10 GMT", now) == 10
        assert parse_retry_after("Wed, 03 Dec 2025 00:00:10", now) == 10
        assert parse_retry_after("Tue, 02 Dec 2025 00:00:00 GMT", now) == 0
        assert parse_retry_after("soon") is None

    @pytest.mark.parametrize("value", ["nan", "NaN", "inf", "-inf", "Infinity", "-4", "+4", "1e1", "1_0", "0x10", "٣"])
    def test_a_retry_after_that_is_not_delay_seconds_is_ignored(self, value: str) -> None:
        assert parse_retry_after(value, 1_764_720_000.0) is None

    @pytest.mark.parametrize(
        "value",
        [
            "Wed, 03 Dec 2025 00:00:10 GMT",  # IMF-fixdate
            "Wednesday, 03-Dec-25 00:00:10 GMT",  # RFC 850
            "Wed Dec  3 00:00:10 2025",  # asctime
        ],
    )
    @pytest.mark.parametrize("zone", ["UTC", "America/Los_Angeles", "Asia/Tokyo"])
    def test_reads_every_http_date_form_as_gmt_in_any_local_time_zone(
        self, value: str, zone: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        if not hasattr(time, "tzset"):  # pragma: no cover (Windows)
            pytest.skip("time.tzset is POSIX only")
        monkeypatch.setenv("TZ", zone)
        time.tzset()
        try:
            assert parse_retry_after(value, 1_764_720_000.0) == 10
        finally:
            monkeypatch.undo()
            time.tzset()


class TestFailures:
    def test_a_timeout_is_a_timeout_error_after_the_retries(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.ReadTimeout("a"), httpx.ConnectTimeout("b"), httpx.PoolTimeout("c"))
        with pytest.raises(IsentError) as error:
            client.domains.list()
        assert error.value.name == "timeout"
        assert error.value.status_code is None
        assert error.value.headers is None
        assert "30 s" in error.value.message

    def test_uses_the_client_and_per_call_timeout(self, stub: Stub) -> None:
        seen: list[object] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request.extensions["timeout"])
            return json_response()

        isent = make(stub, timeout=5)
        stub.queue(record, record)
        isent.domains.list()
        isent.domains.list(request_options={"timeout": 1.5})
        assert seen == [
            {"connect": 5.0, "read": 5.0, "write": 5.0, "pool": 5.0},
            {"connect": 1.5, "read": 1.5, "write": 1.5, "pool": 1.5},
        ]

    def test_a_network_error(self, client: Isent, stub: Stub) -> None:
        stub.queue(*[httpx.ConnectError("connection refused")] * 3)
        with pytest.raises(IsentError) as error:
            client.domains.list()
        assert error.value.name == "network_error"
        assert "connection refused" in error.value.message
        assert error.value.status_code is None

    def test_other_request_errors_are_not_retried(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.DecodingError("bad gzip"))
        with pytest.raises(IsentError, match="network_error"):
            client.domains.list()
        assert len(stub.requests) == 1

    def test_a_success_body_that_is_not_json(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.Response(200, text="<html>"), httpx.Response(200, json=[1]))
        for _ in range(2):
            with pytest.raises(IsentError) as error:
                client.domains.get("dom_1")
            assert error.value.name == "unknown_error"
            assert error.value.status_code == 200

    def test_an_empty_success_body(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.Response(200))
        assert client.domains.get("dom_1").id is None

    def test_an_error_body_that_is_not_json_or_not_an_error(self, client: Isent, stub: Stub) -> None:
        stub.queue(
            httpx.Response(404, text="<html>Not Found</html>", headers={"x-vercel-id": "fra1::abc"}),
            httpx.Response(400, json={"error": "nope"}),
        )
        with pytest.raises(IsentError) as error:
            client.domains.get("dom_1")
        assert error.value.name == "unknown_error"
        assert error.value.status_code == 404
        assert error.value.request_id == "fra1::abc"
        assert "404 Not Found" in error.value.message
        with pytest.raises(IsentError, match="unknown_error"):
            client.domains.get("dom_1")


class TestErrors:
    def test_parses_the_api_error(self, client: Isent, stub: Stub) -> None:
        stub.queue(
            httpx.Response(
                422,
                json={"statusCode": 422, "name": "validation_error", "message": "`to` is required."},
                headers={"x-request-id": "req_1", "ratelimit-remaining": "9"},
            )
        )
        with pytest.raises(IsentError) as caught:
            client.emails.send(to="")
        error = caught.value
        assert error.name == "validation_error"
        assert error.name in API_ERROR_NAMES
        assert error.message == "`to` is required."
        assert error.status_code == 422
        assert error.request_id == "req_1"
        assert error.headers is not None
        assert error.headers["ratelimit-remaining"] == "9"
        assert str(error) == "validation_error (422): `to` is required."
        assert "req_1" in repr(error)

    def test_takes_the_status_from_http_not_the_body(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.Response(403, json={"statusCode": "0", "name": "forbidden", "message": "No."}))
        with pytest.raises(IsentError) as error:
            client.domains.list()
        assert error.value.status_code == 403

    def test_keeps_error_names_it_does_not_know(self, client: Isent, stub: Stub) -> None:
        stub.queue(httpx.Response(400, json={"name": "brand_new_error", "message": "New."}))
        with pytest.raises(IsentError) as error:
            client.domains.list()
        assert error.value.name == "brand_new_error"

    def test_client_errors_have_no_status(self) -> None:
        error = IsentError("timeout", "slow")
        assert str(error) == "timeout: slow"
        assert error.request_id is None


class TestResponseInfo:
    def test_exposes_status_headers_rate_limit_and_request_id(self, client: Isent, stub: Stub) -> None:
        stub.queue(
            json_response(
                201,
                {"id": "dom_1"},
                {
                    "ratelimit-limit": "10",
                    "ratelimit-remaining": "9",
                    "ratelimit-reset": "1",
                    "x-request-id": "req_9",
                },
            )
        )
        domain = client.domains.create(name="mail.acme.com")
        info = domain.last_response
        assert info is not None
        assert info.status_code == 201
        assert info.headers["RateLimit-Limit"] == "10"
        assert info.rate_limit is not None
        assert (info.rate_limit.limit, info.rate_limit.remaining, info.rate_limit.reset) == (10, 9, 1)
        assert info.request_id == "req_9"
        assert info.idempotent_replayed is False

    def test_rate_limit_is_none_without_the_headers(self, client: Isent, stub: Stub) -> None:
        stub.queue(json_response(headers={"ratelimit-limit": "x"}))
        info = client.domains.list().last_response
        assert info is not None
        assert info.rate_limit is None
        assert info.request_id is None


class TestClient:
    def test_needs_a_key(self) -> None:
        with pytest.raises(IsentError) as error:
            Isent()
        assert error.value.name == "missing_api_key"
        assert "ISENT_API_KEY" in error.value.message
        with pytest.raises(IsentError, match="missing_api_key"):
            AsyncIsent("  ")

    def test_reads_isent_api_key_and_isent_base_url(self, monkeypatch: pytest.MonkeyPatch, stub: Stub) -> None:
        monkeypatch.setenv("ISENT_API_KEY", "is_test_env")
        monkeypatch.setenv("ISENT_BASE_URL", "https://example.test/v9/")
        with httpx.Client(transport=httpx.MockTransport(stub.handle)) as http:
            isent = Isent(http_client=http)
            isent.domains.list()
        assert stub.last.headers["authorization"] == "Bearer is_test_env"
        assert str(stub.last.url) == "https://example.test/v9/domains"
        assert isent.base_url == "https://example.test/v9"

    def test_prefers_the_arguments(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ISENT_API_KEY", "is_test_env")
        monkeypatch.setenv("ISENT_BASE_URL", "https://example.test")
        with Isent("is_test_arg", base_url="https://other.test") as isent:
            assert isent._http.config.api_key == "is_test_arg"
            assert repr(isent) == "Isent(base_url='https://other.test')"

    def test_defaults_to_the_production_api(self) -> None:
        isent = Isent("is_test_x")
        assert isent.base_url == "https://api.isent.dev/v1"
        assert isent._http.config.timeout == 30
        assert isent._http.config.max_retries == 2
        isent.close()
        assert isent._http.client.is_closed

    def test_rejects_negative_retries(self) -> None:
        with pytest.raises(ValueError, match="max_retries"):
            Isent("is_test_x", max_retries=-1)

    def test_leaves_your_http_client_open(self, stub: Stub) -> None:
        http = httpx.Client(transport=httpx.MockTransport(stub.handle))
        with Isent("is_test_x", http_client=http):
            pass
        assert not http.is_closed
        http.close()

    def test_version_matches_the_package_metadata(self) -> None:
        from importlib.metadata import version

        assert version("isent") == __version__
        assert re.fullmatch(r"\d+\.\d+\.\d+(\.dev\d+)?", __version__)


class TestAsync:
    async def test_retries_with_the_same_key_and_waits(
        self, aclient: AsyncIsent, stub: Stub, sleeps: list[float]
    ) -> None:
        stub.queue(api_error(429, "rate_limit_exceeded", {"retry-after": "2"}), json_response(body={"id": "em_1"}))
        sent = await aclient.emails.send(**SEND)  # type: ignore[arg-type]
        assert sent.id == "em_1"
        assert sleeps == [2.0]
        assert len({r.headers["idempotency-key"] for r in stub.requests}) == 1

    async def test_raises_errors(self, aclient: AsyncIsent, stub: Stub) -> None:
        stub.queue(api_error(404, "not_found"))
        with pytest.raises(IsentError) as error:
            await aclient.domains.get("dom_x")
        assert (error.value.name, error.value.status_code) == ("not_found", 404)
        stub.queue(*[httpx.ReadTimeout("slow")] * 3)
        with pytest.raises(IsentError, match="timeout"):
            await aclient.domains.list()

    async def test_closes_the_client_it_made(self) -> None:
        isent = AsyncIsent("is_test_x")
        await isent.aclose()
        assert isent._http.client.is_closed
        assert repr(isent) == "AsyncIsent(base_url='https://api.isent.dev/v1')"


def test_encode_path() -> None:
    assert encode_path("a@b.c+d") == "a@b.c+d"
    assert encode_path("ü/ ") == "%C3%BC%2F%20"
