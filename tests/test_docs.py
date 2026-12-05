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


def test_citation_and_readme_cite_the_current_version() -> None:
    from microbook import __version__

    root = DOCS.parent
    cff = (root / "CITATION.cff").read_text()
    assert re.search(r'^version: "([^"]+)"$', cff, re.M)[1] == __version__, "update version in CITATION.cff"
    bibtex = re.search(r"^  version = \{([^}]+)\},$", (root / "README.md").read_text(), re.M)
    assert bibtex is not None and bibtex[1] == __version__, "update the BibTeX version in the README"
