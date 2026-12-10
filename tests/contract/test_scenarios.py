"""Runs every shared scenario (tests/contract/scenarios.json) through both clients against a Prism mock.

Prism validates each request (path, query, headers and body) against the OpenAPI document and answers from its
schemas, so a passing scenario also proves the SDK sends what the contract describes. See tests/contract/README.md.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from isent import API_ERROR_NAMES, AsyncIsent, Isent, IsentError, Model

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = json.loads((ROOT / "tests" / "contract" / "scenarios.json").read_text())["scenarios"]
SPEC = json.loads((ROOT / "openapi" / "isent.openapi.json").read_text())
OPERATIONS = {
    op["operationId"]: (path, op) for path, item in SPEC["paths"].items() for op in item.values() if "operationId" in op
}


@dataclass
class Exchange:
    request: httpx.Request
    status: int

    @property
    def body(self) -> Any:
        return json.loads(self.request.content) if self.request.content else None


class Recorder(httpx.BaseTransport, httpx.AsyncBaseTransport):
    """A real transport that keeps every request it sends and the status it got."""

    def __init__(self) -> None:
        self.exchanges: list[Exchange] = []
        self._sync = httpx.HTTPTransport()
        self._async = httpx.AsyncHTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self._sync.handle_request(request)
        response.read()
        self.exchanges.append(Exchange(request, response.status_code))
        return response

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self._async.handle_async_request(request)
        await response.aread()
        self.exchanges.append(Exchange(request, response.status_code))
        return response

    def close(self) -> None:
        self._sync.close()

    async def aclose(self) -> None:
        await self._async.aclose()


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def arguments(scenario: dict[str, Any]) -> tuple[list[Any], dict[str, Any]]:
    """The method's arguments: path parameters in path order, then the body or query as keyword arguments."""
    path, op = OPERATIONS[scenario["operation"]]
    args: list[Any] = [scenario["path"][name] for name in re.findall(r"\{([^}]+)\}", path)]
    kwargs: dict[str, Any] = {}
    schema = (op.get("requestBody") or {}).get("content", {}).get("application/json", {}).get("schema", {})
    if schema.get("type") == "array":
        args.append(scenario.get("body", []))
    else:
        kwargs.update({("from_" if k == "from" else k): v for k, v in scenario.get("body", {}).items()})
    kwargs.update(scenario.get("query", {}))
    options = scenario.get("options", {})
    if "idempotency_key" in options:
        kwargs["idempotency_key"] = options["idempotency_key"]
    if "headers" in options:
        kwargs["request_options"] = {"headers": options["headers"]}
    return args, kwargs


def method(client: Isent | AsyncIsent, operation: str, iterate: bool = False) -> Any:
    *resources, name = operation.split(".")
    target: Any = client
    for resource in resources:
        target = getattr(target, snake(resource))
    return getattr(target, "iterate" if iterate else snake(name))


def check_headers(expected: dict[str, str], actual: httpx.Headers) -> None:
    for key, value in expected.items():
        if value == "$present":
            assert key in actual, key
        elif value == "$absent":
            assert key not in actual, key
        else:
            assert actual.get(key) == value, key


def check_rejected(scenario: dict[str, Any], exchanges: list[Exchange], refused: ValueError | None) -> None:
    """A ``rejected`` scenario: the call raises ValueError and nothing is sent."""
    assert refused is not None, "the call was refused with ValueError"
    assert len(exchanges) == scenario["expect"].get("attempts", 0)


def check(scenario: dict[str, Any], exchanges: list[Exchange], result: Model | None, error: IsentError | None) -> None:
    want = scenario["expect"]
    assert exchanges, "a request was sent"
    final = exchanges[-1]
    assert final.status == want["status"]
    assert len(exchanges) == want.get("attempts", 1)
    if "error" in want:
        assert error is not None, "an error was raised"
        if want["error"]["name"] == "$api_error":
            assert error.name in API_ERROR_NAMES, error.name
        else:
            assert error.name == want["error"]["name"]
        if "status_code" in want["error"]:
            assert error.status_code == want["error"]["status_code"]
    else:
        assert error is None, error
        assert result is not None
        data = result.to_dict()
        for key in want.get("data_keys", []):
            assert key in data, key
            assert hasattr(result, "from_" if key == "from" else key), key
    if "request_headers" in want:
        check_headers(want["request_headers"], final.request.headers)
    if "request_body" in want:
        assert final.body == want["request_body"]
    if "response_headers" in want:
        headers = error.headers if error is not None else result.last_response.headers  # type: ignore[union-attr]
        assert headers is not None
        check_headers(want["response_headers"], headers)
    if len(exchanges) > 1:
        keys = {exchange.request.headers.get("idempotency-key") for exchange in exchanges}
        assert len(keys) == 1, "retries reuse the Idempotency-Key"


def check_pages(scenario: dict[str, Any], exchanges: list[Exchange], ids: list[str]) -> None:
    want = scenario["expect"]
    assert len(exchanges) == want.get("attempts", scenario["paginate"]["pages"])
    for i, exchange in enumerate(exchanges):
        assert exchange.status == want["status"]
        params = exchange.request.url.params
        if i > 0:
            assert params.get("after") == ids[-1], "after is the last id of the previous page"
        assert params.get("limit") == str(scenario["query"]["limit"])


def client_options(prism_url: str, scenario: dict[str, Any]) -> dict[str, Any]:
    return {"base_url": prism_url, "max_retries": scenario.get("options", {}).get("max_retries", 0)}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
def test_sync(prism_url: str, scenario: dict[str, Any]) -> None:
    recorder = Recorder()
    with (
        httpx.Client(transport=recorder) as http,
        Isent("is_test_contract", http_client=http, **client_options(prism_url, scenario)) as isent,
    ):
        args, kwargs = arguments(scenario)
        if "paginate" in scenario:
            iterator: Iterator[Any] = method(isent, scenario["operation"], iterate=True)(*args, **kwargs)
            ids = []
            for item in iterator:
                ids.append(item.id)
                if len(recorder.exchanges) >= scenario["paginate"]["pages"]:
                    break
            check_pages(scenario, recorder.exchanges, ids)
            return
        if scenario["expect"].get("rejected"):
            refused: ValueError | None = None
            try:
                method(isent, scenario["operation"])(*args, **kwargs)
            except ValueError as exc:
                refused = exc
            check_rejected(scenario, recorder.exchanges, refused)
            return
        result: Model | None = None
        error: IsentError | None = None
        try:
            result = method(isent, scenario["operation"])(*args, **kwargs)
        except IsentError as exc:
            error = exc
        check(scenario, recorder.exchanges, result, error)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
async def test_async(prism_url: str, scenario: dict[str, Any]) -> None:
    recorder = Recorder()
    async with httpx.AsyncClient(transport=recorder) as http:
        isent = AsyncIsent("is_test_contract", http_client=http, **client_options(prism_url, scenario))
        args, kwargs = arguments(scenario)
        if "paginate" in scenario:
            iterator: AsyncIterator[Any] = method(isent, scenario["operation"], iterate=True)(*args, **kwargs)
            ids = []
            async for item in iterator:
                ids.append(item.id)
                if len(recorder.exchanges) >= scenario["paginate"]["pages"]:
                    break
            check_pages(scenario, recorder.exchanges, ids)
            return
        if scenario["expect"].get("rejected"):
            refused: ValueError | None = None
            try:
                await method(isent, scenario["operation"])(*args, **kwargs)
            except ValueError as exc:
                refused = exc
            check_rejected(scenario, recorder.exchanges, refused)
            return
        result: Model | None = None
        error: IsentError | None = None
        try:
            result = await method(isent, scenario["operation"])(*args, **kwargs)
        except IsentError as exc:
            error = exc
        check(scenario, recorder.exchanges, result, error)
