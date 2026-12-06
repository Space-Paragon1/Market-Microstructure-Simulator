# Contributing to microbook

Thank you for helping. Bug reports, questions, documentation fixes, new agents,
strategies and analyses are all welcome. This page explains how to set up, which
checks a change must pass, and the conventions the code follows.

By taking part you agree to follow the [code of conduct](CODE_OF_CONDUCT.md). To
report a security problem, follow [SECURITY.md](SECURITY.md) instead of opening a
public issue.

## Before you start

- **Small fixes** (a typo, a broken link, a clear bug with an obvious fix): open
  a pull request directly.
- **Anything larger** (a new feature, a new agent, a change to the market model
  or to the public API): open an issue first and describe what you want to do.
  The project follows a fixed [roadmap](ROADMAP.md) to 1.0; new ideas are
  welcome and go to its "After 1.0" list unless the maintainer moves them in.

## Setup

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/Space-Paragon1/Market-Microstructure-Simulator.git
cd Market-Microstructure-Simulator
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,docs]"
pre-commit install          # ruff lint and format on every commit
```

## Checks

CI runs all of these on every pull request; run them before you push:

```bash
pytest --cov                                    # tests, with a 90% branch-coverage floor
ruff check . && ruff format --check .           # lint and formatting
mypy                                            # strict type checking of src/
mkdocs build --strict                           # the documentation site
pre-commit run --all-files                      # the commit hooks on every file
```

The test suite takes about 40 seconds. It includes:

- `tests/test_book_model.py`: model-based differential testing of the matching
  engine against a naive reference book (Hypothesis). Any change to `book.py`
  must keep it passing.
- `tests/test_sim_determinism.py`: golden digests of seeded runs. If your change
  alters simulated output on purpose (a recalibration, a bug fix), update the
  digests and say so in the changelog. If it alters output by accident, find out
  why.
- `tests/test_public_api.py`: a snapshot of every public name. Adding, removing
  or renaming one fails this test until you update the snapshot on purpose.
- `tests/test_docs_snippets.py`: runs every Python snippet in `docs/` and checks
  that it prints the output shown under it. If your change moves a number in
  the docs, update the page.

## Conventions

**Code**

- Pure Python, no runtime dependencies. Optional features go behind an extra
  (`[plot]`, `[rl]`), imported only where they are used.
- Type annotations everywhere in `src/`; `mypy --strict` must pass.
- Every public module, class, function and method has a docstring (NumPy style),
  and every field of a public dataclass has a docstring under it. They become
  the [API reference](https://space-paragon1.github.io/Market-Microstructure-Simulator/reference/).
  Cross-reference other names with Markdown links, as the existing docstrings
  do: ``[`LimitOrderBook`][microbook.LimitOrderBook]``.
- Lines are at most 120 characters; ruff formats the rest.

**Determinism.** A given version, seed and configuration must produce identical
results on every supported Python. Draw random numbers only from a
`random.Random` seeded from the run seed and the agent's name, never from the
global `random` module, the clock, or iteration over a `set`. Keep draws that
decide *when and what* an agent sends separate from draws that depend on the
state of the book, so a strategy added to the market does not shift the
background flow (common random numbers; see `NoiseTrader` for the pattern).

**Public API.** It is every name in `__all__` of `microbook`, `microbook.sim`,
`microbook.stylized`, `microbook.replay` and `microbook.rl`. Read the
[stability policy](https://space-paragon1.github.io/Market-Microstructure-Simulator/stability/)
before changing any of them: a rename keeps the old name working, with a
`DeprecationWarning`, until the next major release.

**Changelog.** Every user-visible change gets a line under "Unreleased" in
[CHANGELOG.md](CHANGELOG.md), in the right section (Added, Changed, Deprecated,
Removed, Fixed).

**Numbers in the docs and README** come from code in the repository: an
example script, a benchmark, or a snippet that the docs tests run. Do not edit a
number by hand; rerun what produces it.

**Commits** have a short subject that starts with an area (`sim:`, `book:`,
`docs:`, `tests:`, `build:`, `examples:`) and a body that says why.

## Adding a strategy

A strategy subclasses [`Strategy`](src/microbook/sim/strategy.py) and returns
`Action`s from its hooks; [Getting started](docs/getting-started.md) walks
through one. A market maker should subclass `TwoSidedQuoter` and implement
`compute_quotes`, which gives it passive rounding, post-only quotes and
queue-preserving requotes for free (`MarketMaker` is the smallest example).

For a strategy that belongs in the library:

1. Put it in `src/microbook/sim/` (market makers in `strategies_mm.py`) with a
   config dataclass if it has more than a few parameters, named `<Name>Config`.
2. Export it from `microbook/sim/__init__.py` and add it to the snapshot in
   `tests/test_public_api.py` and to a page in `docs/reference/`.
3. Test its behaviour, not just that it runs: for example, that its quotes skew
   the right way with inventory, or that it never crosses the spread.
4. If it competes with the existing market makers, add it to
   `examples/compare_market_makers.py` so it is measured the same way.

## Adding a background agent

Agents live in `src/microbook/sim/agents.py` and are wired into the market by
`build_market()` in `scenarios.py`.

1. Write the agent as a `Strategy`, with a config dataclass in which every
   field has a docstring. Seed its random streams from the run seed and its name,
   as above, so runs stay reproducible and comparisons stay paired.
2. Add an optional field to `MarketConfig` (default `None` or off), so existing
   markets and the golden digests do not change.
3. Test the mechanism the agent exists for. If it is meant to produce a stylized
   fact, measure that fact with `microbook.stylized` in a test.
4. If it changes `MarketConfig.realistic()`, rerun `examples/stylized_facts.py`
   and update the tables in the README and `docs/concepts/realism.md`.

## Pull requests

- Keep a pull request to one change, and say in its description what it changes
  and why. The template lists what to check.
- Add or update tests and docs with the code.
- CI must pass. A maintainer reviews every pull request; expect questions.
