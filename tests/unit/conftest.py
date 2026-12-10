from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any, TypeAlias

import httpx
import pytest

from isent import AsyncIsent, Isent, _core

Reply: TypeAlias = httpx.Response | Exception | Callable[[httpx.Request], httpx.Response]

DEFAULT_BODY = {"object": "list", "has_more": False, "data": [], "id": "obj_1"}


def json_response(status: int = 200, body: Any = None, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=DEFAULT_BODY if body is None else body, headers=headers)


def api_error(status: int, name: str = "validation_error", headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json={"statusCode": status, "name": name, "message": f"{name}!"}, headers=headers)


class Stub:
    """The HTTP stub every unit test talks to: records requests and answers from a queue (default: 200 {})."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.replies: list[Reply] = []

    def queue(self, *replies: Reply) -> Stub:
        self.replies.extend(replies)
        return self

    def handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        reply = self.replies.pop(0) if self.replies else json_response()
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return reply(request)
        return reply

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    def body(self, index: int = -1) -> Any:
        content = self.requests[index].content
        return json.loads(content) if content else None


@pytest.fixture
def stub() -> Stub:
    return Stub()


@pytest.fixture
def client(stub: Stub) -> Iterator[Isent]:
    with httpx.Client(transport=httpx.MockTransport(stub.handle)) as http:
        yield Isent("is_test_unit", base_url="https://api.test/v1", http_client=http)


@pytest.fixture
async def aclient(stub: Stub) -> AsyncIterator[AsyncIsent]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(stub.handle))
    async with AsyncIsent("is_test_unit", base_url="https://api.test/v1", http_client=http) as isent:
        yield isent
    await http.aclose()


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Retries never really wait in tests; the waits are recorded here."""
    waits: list[float] = []

    async def asleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(_core, "sleep", waits.append)
    monkeypatch.setattr(_core, "asleep", asleep)
    return waits


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ISENT_API_KEY", raising=False)
    monkeypatch.delenv("ISENT_BASE_URL", raising=False)
