# API reference

Generated from the docstrings. The [public API](../stability.md) is what these pages
list: every name is importable from the package shown on its page (`microbook`,
`microbook.sim`, `microbook.stylized`, `microbook.replay` or `microbook.rl`).

| Page | Contents |
|---|---|
| [Order book](book.md) | `LimitOrderBook`, `Order`, enums, `Fill`, `ExecutionReport` |
| [Simulator](simulator.md) | `MarketSimulator`, `SimResult`, `Strategy`, `Action`, events |
| [Strategies](strategies.md) | the market makers and `TWAPExecutor` |
| [Market and agents](market.md) | `MarketConfig`, `build_market`, the background agents, Hawkes and open-loop flow |
| [Analytics](analytics.md) | `Portfolio`, `ExecutionMetrics`, markouts, PnL and inventory statistics |
| [Stylized facts](stylized.md) | return and order-flow statistics, square-root impact |
| [Historical replay](replay.md) | LOBSTER I/O, reconstruction check, replay backtests |
| [Reinforcement learning](rl.md) | the Gymnasium market-making environment |
