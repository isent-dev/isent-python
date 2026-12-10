"""Every operation sends the right method, path, query and body, on both clients, and returns its typed object."""

from __future__ import annotations

import pytest

from isent import AsyncIsent, Isent

from .conftest import Stub
from .operations import IDEMPOTENT, OPERATIONS, Operation

IDS = [op.id for op in OPERATIONS]


def check(op: Operation, stub: Stub, result: object) -> None:
    request = stub.last
    assert request.method == op.method
    assert request.url.path == "/v1" + op.path
    assert dict(request.url.params) == op.query
    assert stub.body() == op.body
    if op.body is None:
        assert "content-type" not in request.headers
    else:
        assert request.headers["content-type"] == "application/json"
    assert ("idempotency-key" in request.headers) == (op.id in IDEMPOTENT)
    assert isinstance(result, op.returns)


def test_every_operation_is_listed() -> None:
    assert len(OPERATIONS) == 60
    assert len(set(IDS)) == 60


@pytest.mark.parametrize("op", OPERATIONS, ids=IDS)
def test_sync(op: Operation, client: Isent, stub: Stub) -> None:
    result = op.call(client)
    check(op, stub, result)
    assert result.last_response is not None
    assert result.last_response.status_code == 200


@pytest.mark.parametrize("op", OPERATIONS, ids=IDS)
async def test_async(op: Operation, aclient: AsyncIsent, stub: Stub) -> None:
    result = await op.call(aclient)
    check(op, stub, result)
