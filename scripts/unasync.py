"""Write the synchronous client (src/isent/_sync) from the asyncio one (src/isent/_async).

The two clients share one implementation: every resource is written once, for asyncio, and this script makes the
blocking twin by dropping ``async``/``await`` and the ``Async`` prefix. Run it after changing src/isent/_async:

    uv run python scripts/unasync.py          # rewrite src/isent/_sync
    uv run python scripts/unasync.py --check  # fail when src/isent/_sync is out of date (CI)
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "isent" / "_async"
TARGET = ROOT / "src" / "isent" / "_sync"

RULES: list[tuple[str, str]] = [
    (r"\bAsync(?=[A-Z])", ""),
    (r"\basync def\b", "def"),
    (r"\basync for\b", "for"),
    (r"\basync with\b", "with"),
    (r"\bawait ", ""),
    (r"\b__aenter__\b", "__enter__"),
    (r"\b__aexit__\b", "__exit__"),
    (r"\baclose\b", "close"),
    (r"\b_core\.asleep\b", "_core.sleep"),
    (r"\baiter_bytes\b", "iter_bytes"),
    (r", for asyncio\.", "."),
    (r"The asyncio client\. .*", 'The synchronous client, made from ``isent._async`` by scripts/unasync.py."""'),
]


def transform(source: str, name: str) -> str:
    for pattern, replacement in RULES:
        source = re.sub(pattern, replacement, source)
    header = f"# Made from isent/_async/{name} by scripts/unasync.py: edit that file, then run the script.\n"
    return header + source


def ruff(source: str, path: Path, *args: str) -> str:
    command = [sys.executable, "-m", "ruff", *args, "--stdin-filename", str(path), "-"]
    return subprocess.run(command, input=source, capture_output=True, text=True, check=True, cwd=ROOT).stdout


def tidy(source: str, path: Path) -> str:
    """Sort the renamed imports and format, as ruff would."""
    return ruff(ruff(source, path, "check", "--select", "I", "--fix", "--exit-zero", "--quiet"), path, "format")


def main(check: bool) -> int:
    expected = {
        TARGET / path.name: tidy(transform(path.read_text(), path.name), TARGET / path.name)
        for path in sorted(SOURCE.glob("*.py"))
    }
    stale = [path for path, text in expected.items() if not path.exists() or path.read_text() != text]
    extra = [path for path in TARGET.glob("*.py") if path not in expected]
    if check:
        for path in [*stale, *extra]:
            print(f"out of date: {path.relative_to(ROOT)}", file=sys.stderr)
        if stale or extra:
            print("Run `uv run python scripts/unasync.py` and commit src/isent/_sync.", file=sys.stderr)
            return 1
        return 0
    TARGET.mkdir(exist_ok=True)
    for path in stale:
        path.write_text(expected[path])
    for path in extra:
        path.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
