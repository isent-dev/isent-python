"""What PyPI shows and what the source distribution ships."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

tomllib = pytest.importorskip("tomllib")  # Python 3.11 or later

PYPROJECT: dict[str, Any] = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text())


def test_is_marked_stable() -> None:
    statuses = [c for c in PYPROJECT["project"]["classifiers"] if c.startswith("Development Status")]
    assert statuses == ["Development Status :: 5 - Production/Stable"]


def test_the_sdist_leaves_out_the_tests() -> None:
    # They read openapi/ and tests/contract/, which exist only in the repository.
    include = PYPROJECT["tool"]["hatch"]["build"]["targets"]["sdist"]["include"]
    assert not [path for path in include if path.startswith("tests")]
