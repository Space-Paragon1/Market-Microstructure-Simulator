"""The documentation site stays in step with the code."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_public_api import PUBLIC_API

DOCS = Path(__file__).resolve().parent.parent / "docs"
DIRECTIVE = re.compile(r"^::: (microbook[\w.]*)\s*$", re.M)

# The native CI job runs a copy of tests/ outside the checkout.
pytestmark = pytest.mark.skipif(not (DOCS / "reference").is_dir(), reason="docs/ is not next to tests/")


def documented_objects() -> set[str]:
    found: set[str] = set()
    for page in (DOCS / "reference").glob("*.md"):
        found.update(DIRECTIVE.findall(page.read_text()))
    return found


def test_api_reference_covers_the_public_api() -> None:
    documented = documented_objects()
    missing = [
        f"{module}.{name}"
        for module, names in PUBLIC_API.items()
        for name in names
        if name != "__version__" and f"{module}.{name}" not in documented
    ]
    assert not missing, f"add these to a page in docs/reference/: {missing}"


def test_api_reference_documents_only_public_names() -> None:
    public = {f"{m}.{n}" for m, names in PUBLIC_API.items() for n in names} | set(PUBLIC_API)
    stray = sorted(documented_objects() - public)
    assert not stray, f"docs/reference/ documents non-public objects: {stray}"
