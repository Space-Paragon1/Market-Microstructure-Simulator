"""Event-driven simulation, strategies and analytics built on the `microbook` matching engine."""

from .agents import (
    FundamentalValue,
    HawkesConfig,
    HawkesProcess,
    InformedConfig,
    InformedTrader,
    MetaorderConfig,
    MetaorderTrader,
    NoiseConfig,
    NoiseTrader,
)
from .analytics import (
    TimeSeries,
    format_table,
    inventory_stats,
    markouts,
    max_drawdown,
    mid_at,
    pnl_stats,
    strategy_report,
)
from .events import Event, EventType
from .execution_metrics import ExecutionMetrics, FillRecord
from .metrics import imbalance
from .orderflow import FlowConfig, PoissonOrderFlow
from .portfolio import Portfolio
from .scenarios import Market, MarketConfig, build_market
from .simulator import MarketSimulator, SimResult
from .strategies_mm import (
    AdaptiveConfig,
    AdaptiveMarketMaker,
    AvellanedaStoikovConfig,
    AvellanedaStoikovMarketMaker,
)
from .strategy import Action, MarketMaker, Strategy, TWAPExecutor, TwoSidedQuoter

__all__ = [
    "Action",
    "AdaptiveConfig",
    "AdaptiveMarketMaker",
    "AvellanedaStoikovConfig",
    "AvellanedaStoikovMarketMaker",
    "Event",
    "EventType",
    "ExecutionMetrics",
    "FillRecord",
    "FlowConfig",
    "FundamentalValue",
    "HawkesConfig",
    "HawkesProcess",
    "InformedConfig",
    "InformedTrader",
    "Market",
    "MarketConfig",
    "MarketMaker",
    "MarketSimulator",
    "MetaorderConfig",
    "MetaorderTrader",
    "NoiseConfig",
    "NoiseTrader",
    "PoissonOrderFlow",
    "Portfolio",
    "SimResult",
    "Strategy",
    "TWAPExecutor",
    "TimeSeries",
    "TwoSidedQuoter",
    "build_market",
    "format_table",
    "imbalance",
    "inventory_stats",
    "markouts",
    "max_drawdown",
    "mid_at",
    "pnl_stats",
    "strategy_report",
]


_DEPRECATED = {"AdaptiveMMConfig": "AdaptiveConfig"}


def __getattr__(name: str) -> object:
    """Resolve deprecated aliases (removed in 2.0) with a warning."""
    if name in _DEPRECATED:
        import warnings

        new = _DEPRECATED[name]
        warnings.warn(f"microbook.sim.{name} is deprecated; use {new}", DeprecationWarning, stacklevel=2)
        return globals()[new]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
