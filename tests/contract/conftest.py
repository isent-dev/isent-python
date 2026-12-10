"""The Prism mock of openapi/isent.openapi.json the contract scenarios run against.

Set ISENT_CONTRACT_URL to use a running mock. Otherwise one is started from the workspace's locked Prism binary
(tests/contract/prism/node_modules/.bin/prism).

Without either the scenarios are skipped, unless ISENT_CONTRACT_REQUIRED=1 (CI), which fails them instead.
"""

from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "openapi" / "isent.openapi.json"
LOCAL_PRISM = ROOT / "tests" / "contract" / "prism" / "node_modules" / ".bin" / "prism"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def prism_url() -> Iterator[str]:
    url = os.environ.get("ISENT_CONTRACT_URL", "").strip()
    if url:
        yield url.rstrip("/")
        return
    port = _free_port()
    prism_bin = str(LOCAL_PRISM) if LOCAL_PRISM.is_file() else None
    if prism_bin is None:
        message = "No Prism mock: set ISENT_CONTRACT_URL or run `bun install` in tests/contract/prism."
        if os.environ.get("ISENT_CONTRACT_REQUIRED") == "1":
            pytest.fail(message)
        pytest.skip(message)
    command = [prism_bin, "mock", "-h", "127.0.0.1", "-p", str(port), str(SPEC)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log: list[str] = []
    ready = threading.Event()

    def read() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            log.append(line)
            if "Prism is listening" in line:
                ready.set()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + 120
    while not ready.wait(0.5):
        if process.poll() is not None or time.monotonic() > deadline:
            process.kill()
            process.wait()
            reader.join(5)
            process.stdout.close()
            pytest.fail("Prism did not start:\n" + "".join(log))
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        # Closed here, not left to the garbage collector: an unclosed pipe is a ResourceWarning (an error here).
        reader.join(5)
        assert process.stdout is not None
        process.stdout.close()
