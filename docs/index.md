# microbook

A **price-time priority matching engine** and an **event-driven market simulator**
for studying liquidity provision, execution quality and adverse selection, in pure
Python with no runtime dependencies.

```bash
pip install microstructure-sim            # the import name is microbook
```

- **[Getting started](getting-started.md)**: install it, trade against a book, run a
  market and write your first strategy, in about ten minutes.
- **Concepts** explain how it works: the [matching engine](concepts/matching.md),
  [simulation time and latency](concepts/simulation.md), [the market model](concepts/market.md),
  [realism and the stylized facts](concepts/realism.md), and the [metrics](concepts/metrics.md).
- **Guides** walk through larger tasks: [comparing strategies](guides/execution-quality.md),
  [replaying LOBSTER data](guides/replay.md), [reinforcement learning](guides/rl.md), and
  [performance and the native build](guides/native-build.md).
- **[API reference](reference/index.md)**: every public class and function.
- **[Stability and versioning](stability.md)**: what counts as public API and how it changes.
- **[Changelog](changelog.md)**.

Every Python snippet on this site runs in CI, and the output shown under it is
the output it prints.
