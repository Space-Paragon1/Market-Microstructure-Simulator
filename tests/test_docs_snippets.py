"""Every Python snippet in the documentation runs, and prints what the page says it prints.

The Python blocks of a page run in order in one namespace, like a reader pasting
them into one interpreter session. Each top-level statement runs on its own, and
when it prints something and is followed directly by a block of ``# ...``
comment lines, those lines are the expected output::

    print(lob.best_bid(), lob.best_ask())
    # 100.03 None

A comment that follows a statement printing nothing is prose and is not
checked. A block preceded by ``<!-- docs-test: skip -->`` (for example one that
needs a licensed data file) is not run.
"""

from __future__ import annotations

import ast
import contextlib
import io
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SKIP_MARK = "<!-- docs-test: skip -->"
FENCE = re.compile(r"^(?P<indent>[ \t]*)```(?P<lang>[\w-]*)[^\n]*\n(?P<body>.*?)^(?P=indent)```[ \t]*$", re.M | re.S)

# The native CI job runs a copy of tests/ outside the checkout.
pytestmark = pytest.mark.skipif(not (DOCS / "reference").is_dir(), reason="docs/ is not next to tests/")


def pages() -> list[Path]:
    """Markdown pages with at least one Python block (the API reference is generated and has none)."""
    found = []
    for path in sorted(DOCS.rglob("*.md")):
        if "demo" in path.relative_to(DOCS).parts:
            continue
        if any(m["lang"] == "python" for m in FENCE.finditer(path.read_text())):
            found.append(path)
    return found


def python_blocks(text: str) -> list[tuple[int, str]]:
    """``(line number, source)`` of each Python block to run."""
    blocks = []
    for m in FENCE.finditer(text):
        if m["lang"] != "python":
            continue
        before = text[: m.start()].rstrip().rsplit("\n", 1)[-1].strip()
        if before == SKIP_MARK:
            continue
        indent = len(m["indent"])
        body = "\n".join(line[indent:] for line in m["body"].splitlines())
        blocks.append((text[: m.start()].count("\n") + 2, body))
    return blocks


def expected_after(lines: list[str], end_lineno: int) -> list[str] | None:
    """The ``# ...`` comment lines right after line ``end_lineno`` (1-based), or ``None``."""
    out = []
    for line in lines[end_lineno:]:
        stripped = line.strip()
        if not stripped.startswith("#"):
            break
        out.append(stripped[2:] if stripped.startswith("# ") else stripped[1:])
    return out or None


def run_block(source: str, namespace: dict[str, object], where: str) -> None:
    lines = source.splitlines()
    for node in ast.parse(source).body:
        code = compile(ast.Module([node], type_ignores=[]), where, "exec")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(code, namespace)
        printed = buf.getvalue()
        expected = expected_after(lines, node.end_lineno or node.lineno)
        if printed and expected is not None:
            got = printed.rstrip("\n").splitlines()
            assert got == expected, f"{where}, line {node.lineno}: printed\n{printed}\nbut the page says\n" + "\n".join(
                expected
            )


@pytest.mark.parametrize("page", pages(), ids=lambda p: str(p.relative_to(DOCS)))
def test_snippets_run_and_print_what_the_page_says(page: Path, tmp_path: Path) -> None:
    namespace: dict[str, object] = {"__name__": "__docs__"}
    cwd = Path.cwd()
    os.chdir(tmp_path)  # snippets that write files write them here
    try:
        for start, source in python_blocks(page.read_text()):
            run_block(source, namespace, f"{page.relative_to(ROOT)}:{start}")
    finally:
        os.chdir(cwd)


def test_the_checker_compares_output() -> None:
    with pytest.raises(AssertionError, match="but the page says"):
        run_block("print(1 + 1)\n# 3\n", {}, "inline")
    run_block("print(1 + 1)\n# 2\n\n# prose after a statement that printed nothing is ignored\nx = 1\n", {}, "inline")
