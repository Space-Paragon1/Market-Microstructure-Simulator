# Roadmap

The plan for this project from start to finish. The finish line is **1.0.0**:

- **Correct.** The matching engine is checked against an independent reference model.
- **Realistic.** The simulated market reproduces the stylized facts, measured against
  the literature and against real market data with the same code.
- **Fast.** The speed is measured and published.
- **Easy to use.** There is a documentation site, tested examples and a live demo.
- **Distributed.** It is on PyPI with a stable, semantically versioned API.
- **Maintained in the open.** It has contributing guides, a code of conduct and a
  citation file.

## How this roadmap is used

- Work proceeds top to bottom. An item is checked off only when its acceptance
  criteria are met and the change is on `main`.
- Items marked **needs you** wait for the maintainer; work on later items continues
  meanwhile.
- New ideas go to [After 1.0](#after-10-not-planned) unless the maintainer moves
  them into a phase. That keeps the scope fixed.

**Status markers**

| Marker | Meaning |
|---|---|
| ✅ | Done: acceptance met and on `main` |
| 🚧 **In progress** | Started; partial work is on `main` |
| ⬜ **To do** | Not started |
| ⬜ **To do (needs you)** | Waits on an action only the maintainer can take |

## Status at a glance

| Phase | Status | Items |
|---|---|---|
| 1–7. Engine, simulator, strategies, realism, research tools, performance, tooling | ✅ Done | all |
| 8. Ship 0.4 | 🚧 Waiting on you | 8.2 done; 8.1 and 8.4 need you; 8.3 and 8.5 follow them |
| 9. Engineering hardening | ✅ Done | 9.1–9.4 |
| 10. Public API and stability | ✅ Done | 10.1–10.3 |
| 11. Documentation site | 🚧 In progress | 11.1–11.5 done; 11.6 waits on 8.1 |
| 12. Validation on real market data | ✅ Done | 12.1–12.2 |
| 13. Community and citation | 🚧 Waiting on you | 13.1–13.4 done; 13.2a needs you |
| 14. 1.0.0 | 🚧 Waiting on you | 14.2 done; 14.1 needs the M2 benchmark; 14.3 needs you |

---

## Phase 1 — Matching engine ✅ (0.1–0.2)

- [x] ✅ Price-time priority limit order book on an integer tick grid, O(1) cancel
- [x] ✅ Order types: limit and market; `GTC` / `IOC` / `FOK`; post-only
- [x] ✅ Self-trade prevention (`CANCEL_RESTING`, `CANCEL_INCOMING`)
- [x] ✅ Exchange-style modify: size reductions keep priority, reprices and increases
      re-queue; `reduce` (cancel by size)
- [x] ✅ FIX-like execution reports; book queries (spread, microprice, queue position,
      depth); invariant checker
- [x] ✅ Model-based differential testing against a naive reference book (Hypothesis)
- [x] ✅ Benchmark on a realistic message mix: 139k → 484k msg/s

## Phase 2 — Event-driven simulator ✅ (0.2)

- [x] ✅ Discrete-event loop with deterministic ordering (time, sequence)
- [x] ✅ Per-strategy order-entry latency, timers, callbacks (`on_fill`, `on_report`, ...)
- [x] ✅ Fill attribution to strategies, mid-price path, PnL and inventory series

## Phase 3 — Strategies and analytics ✅ (0.2)

- [x] ✅ Strategy / Action API and a two-sided quoting base class
- [x] ✅ Market makers: symmetric, adaptive (inventory, volatility, imbalance),
      Avellaneda–Stoikov (finite and rolling horizon); TWAP executor
- [x] ✅ Portfolio with average-cost PnL and maker/taker fees
- [x] ✅ Markouts, slippage vs arrival, spread capture, PnL and inventory statistics

## Phase 4 — Closed-loop market and realism ✅ (0.2–0.4)

- [x] ✅ Latent fundamental value; noise, informed and metaorder traders; Hawkes flow;
      stochastic volatility
- [x] ✅ Common random numbers, so strategies are compared on identical order flow
- [x] ✅ Stylized-facts toolkit (`microbook.stylized`)
- [x] ✅ Realistic preset: fat tails, aggregational Gaussianity, no momentum, volatility
      clustering
- [x] ✅ Realistic preset: long memory in order signs (∝ lag^−0.52) and square-root
      impact (Y = 0.49)

## Phase 5 — Research tools ✅ (0.4)

- [x] ✅ LOBSTER reader/writer, historical replay with queue-position fills,
      reconstruction check, synthetic LOBSTER days
- [x] ✅ Gymnasium market-making environment and a cross-entropy-method example
- [x] ✅ Examples and figures for every result in the README

## Phase 6 — Performance ✅ (0.2–0.4)

- [x] ✅ Engine rewrite for CPython: 3.5× throughput, cancel p50 13.8 → 0.5 µs
- [x] ✅ Optional mypyc build of the engine (1.15× throughput), tested in CI

## Phase 7 — Tooling, packaging and demo ✅ (0.2–0.4)

- [x] ✅ ruff, mypy `--strict`, CI on Python 3.10–3.13 (3.14 from 9.1), Dependabot
- [x] ✅ Hatchling packaging with PEP 639 license metadata; changelog
- [x] ✅ Release workflow: tag → build → PyPI (trusted publishing) → GitHub release
- [x] ✅ Browser demo (Market Maker Playground, Pyodide) and its Pages workflow

---

## Phase 8 — Ship 0.4 🚧 (waiting on you)

- [ ] ⬜ **To do (needs you)** — **8.1** Enable GitHub Pages (Settings → Pages → Source: GitHub
      Actions). Enabling it through the API was blocked by a permission check.
- [x] ✅ **8.2** Push `main`; every CI job passes on GitHub, including the native-build
      job, which has never run there.
- [ ] ⬜ **To do** — **8.3** The playground is live at the Pages URL and runs a simulation. Waits
      for 8.1; the workflow already builds and smoke-tests the site.
- [ ] ⬜ **To do (needs you)** — **8.4** Add a pending trusted publisher on pypi.org (project
      `microstructure-sim`, owner `Space-Paragon1`, repository
      `Market-Microstructure-Simulator`, workflow `release.yml`, environment `pypi`).
- [ ] ⬜ **To do** — **8.5** Tag `v0.4.0` → published on PyPI with a GitHub release. Waits for 8.4;
      if 8.4 is still open at Phase 14, this item is dropped and 1.0.0 is the first
      PyPI release.

## Phase 9 — Engineering hardening ✅

- [x] ✅ **9.1** Python 3.14 support. Acceptance: CI tests 3.10–3.14 (the demo already
      runs on 3.14 through Pyodide); classifiers and badge updated.
- [x] ✅ **9.2** Coverage floor. Acceptance: CI fails below 90% branch coverage
      (currently 95%).
- [x] ✅ **9.3** pre-commit hooks for ruff lint and format. Acceptance:
      `pre-commit run --all-files` is clean.
- [x] ✅ **9.4** Docstrings on every public module, class, function and method.
      Acceptance: ruff's pydocstyle rules for missing docstrings pass on `src/`.

## Phase 10 — Public API and stability ✅

- [x] ✅ **10.1** API review. Everything exported is intentional, consistently named
      and documented, and internal helpers are private. Changes are listed in the
      changelog.
- [x] ✅ **10.2** A test pins the public API surface, so an accidental addition or
      removal fails CI.
- [x] ✅ **10.3** Stability policy, written down. Semantic versioning from 1.0; a
      definition of the public API; deprecations warn for one minor release
      before removal.

## Phase 11 — Documentation site 🚧

- [x] ✅ **11.1** MkDocs (Material) with an API reference generated from the docstrings.
      Acceptance: `mkdocs build --strict` runs in CI.
- [x] ✅ **11.2** Getting started: installation, quickstart, your first strategy.
- [x] ✅ **11.3** Concepts: matching-engine semantics, simulator time and latency, the
      market model, realism and the stylized facts, metrics.
- [x] ✅ **11.4** Guides: comparing strategies (measuring execution quality), replaying
      LOBSTER data, reinforcement learning, performance and the native build.
- [x] ✅ **11.5** Every Python snippet in the docs runs in CI, and its printed output must
      match the output shown on the page (`tests/test_docs_snippets.py`).
- [ ] 🚧 **In progress** — **11.6** Docs served at the Pages root, playground at `/playground/`; README and
      package metadata link to them.
      *Done so far:* the Pages workflow builds the site with `--strict` and publishes it at
      the root, with the playground at `/playground/`; the README, `pyproject.toml`
      (`Documentation` URL), the docs nav and the playground link to each other. *Left:*
      it goes live when 8.1 (enabling Pages) is done.

## Phase 12 — Validation on real market data ✅

- [x] ✅ **12.1** `examples/real_data_facts.py` downloads a fixed window of public trades
      (Kraken BTC/USD, 2024-06-04 UTC, 26,649 trades) and computes the same statistics
      as `examples/stylized_facts.py`. Runs end to end in about a minute; its parsing and
      paging are unit-tested on a fixture, so CI never needs the network.
- [x] ✅ **12.2** A side-by-side table (simulator vs real market) in the README and docs,
      with the caveats (crypto vs equities, trade prices vs mids, clock time vs trade
      time, one day).

## Phase 13 — Community and citation 🚧 (waiting on you)

- [x] ✅ **13.1** `CONTRIBUTING.md`: setup, checks, conventions, how to add an agent or
      a strategy.
- [x] ✅ **13.2** `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1) and `SECURITY.md`
      (GitHub private vulnerability reporting).
- [ ] ⬜ **To do (needs you)** — **13.2a** Turn on private vulnerability reporting (Settings →
      Code security → Private vulnerability reporting), which `SECURITY.md` relies on. It
      is off.
- [x] ✅ **13.3** Issue templates (bug report, feature request) and a pull-request
      template.
- [x] ✅ **13.4** `CITATION.cff` and a "Citing" section in the README. A test keeps
      their version in step with the package.

## Phase 14 — 1.0.0 🚧 (waiting on you)

- [ ] 🚧 **In progress** — **14.1** Final pass: every number in the README and docs regenerated from the
      code at the release commit.
      *Done so far:* `compare_market_makers.py`, `stylized_facts.py` and `rl_market_making.py`
      rerun at 1.0.0; every table matches to the last digit, and the docs' numbers are
      checked by `tests/test_docs_snippets.py`. *Left (needs you):* the engine benchmark
      tables are from an Apple M2; rerun `benchmarks/bench_book.py` there (or replace them,
      naming the machine).
- [x] ✅ **14.2** Version 1.0.0, classifier "Production/Stable", changelog.
- [ ] ⬜ **To do (needs you)** — **14.3** Tag `v1.0.0` → PyPI and a GitHub release. Needs 8.4.

---

## After 1.0 (not planned)

Ideas kept out of the 1.0 scope on purpose:

- Several instruments, cross-asset strategies
- Hidden and iceberg orders
- A continuous-time clock
- Queue-reactive order flow (Huang, Lehalle & Rosenbaum)
- A latent-liquidity impact model. It would make square-root impact independent
  of execution speed, which today it is not; see the README.
- Execution algorithms beyond TWAP: VWAP, POV, Almgren–Chriss
- Reinforcement-learning baselines with Stable-Baselines3
- Prebuilt native wheels
- Move the docs from Material for MkDocs, which reaches end of life on 5 May 2027,
  to its successor Zensical, which reads the same `mkdocs.yml`
