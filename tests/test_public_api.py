"""Pins the public API surface (see the stability policy in README.md).

If one of these tests fails, the public API changed. That is allowed only on
purpose: update the snapshot below and record the change in CHANGELOG.md
(removals and renames after 1.0 need a deprecation period first).
"""

from __future__ import annotations

import importlib
import inspect
import warnings

import pytest

PUBLIC_API = {
    "microbook": [
        "ExecutionReport",
        "Fill",
        "LimitOrderBook",
        "Order",
        "OrderRejected",
        "OrderStatus",
        "OrderType",
        "STPMode",
        "Side",
        "TimeInForce",
        "__version__",
    ],
    "microbook.sim": [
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
    ],
    "microbook.stylized": [
        "MetaorderRecord",
        "StylizedFacts",
        "acf",
        "aggressor_signs",
        "bin_impacts",
        "excess_kurtosis",
        "hill_tail_index",
        "impact_curve",
        "log_lags",
        "metaorder_impacts",
        "power_law_fit",
        "sample_returns",
        "stylized_facts",
    ],
    "microbook.replay": [
        "PRICE_SCALE",
        "BookSnapshot",
        "HistoricalFlow",
        "LobsterDay",
        "Message",
        "MessageType",
        "ReconstructionReport",
        "Replay",
        "build_replay",
        "check_reconstruction",
        "load_lobster",
        "read_lobster_messages",
        "read_lobster_orderbook",
        "synthetic_day",
        "write_lobster",
    ],
    "microbook.rl": ["MarketMakingEnv"],
}

OPTIONAL = {"microbook.rl": ("gymnasium", "numpy")}


def load(module: str):
    for dep in OPTIONAL.get(module, ()):
        pytest.importorskip(dep)
    return importlib.import_module(module)


@pytest.mark.parametrize("module", sorted(PUBLIC_API))
def test_public_names_are_pinned(module: str) -> None:
    mod = load(module)
    assert sorted(mod.__all__) == sorted(PUBLIC_API[module]), (
        f"{module}.__all__ changed: update tests/test_public_api.py and CHANGELOG.md"
    )
    assert len(set(mod.__all__)) == len(mod.__all__), "duplicate names in __all__"


def compiled(obj: object) -> bool:
    """Whether ``obj`` comes from a mypyc-compiled module (which drops class docstrings)."""
    mod = inspect.getmodule(obj)
    return mod is not None and not str(getattr(mod, "__file__", "")).endswith(".py")


@pytest.mark.parametrize("module", sorted(PUBLIC_API))
def test_public_names_resolve_and_are_documented(module: str) -> None:
    mod = load(module)
    assert inspect.getdoc(mod), f"{module} has no module docstring"
    for name in mod.__all__:
        obj = getattr(mod, name)  # raises if __all__ names something undefined
        if (inspect.isclass(obj) or inspect.isfunction(obj)) and not compiled(obj):
            assert inspect.getdoc(obj), f"{module}.{name} has no docstring"


def test_deprecated_aliases_warn_and_still_work() -> None:
    import microbook.sim as sim

    with pytest.warns(DeprecationWarning, match="AdaptiveConfig"):
        cls = sim.AdaptiveMMConfig
    assert cls is sim.AdaptiveConfig
    assert "AdaptiveMMConfig" not in sim.__all__

    ts = sim.TimeSeries(t=[0], mid=[1.0], spread=[0.5], imbalance=[0.1])
    with pytest.warns(DeprecationWarning, match="spread"):
        assert ts.spr == [0.5]
    with pytest.warns(DeprecationWarning, match="imbalance"):
        assert ts.imb == [0.1]


def test_current_names_do_not_warn() -> None:
    import microbook.sim as sim

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ts = sim.TimeSeries()
        assert ts.spread == [] and ts.imbalance == []
        assert sim.AdaptiveConfig().size > 0


def test_unknown_attribute_still_raises() -> None:
    import microbook.sim as sim

    missing = "NoSuchThing"
    with pytest.raises(AttributeError, match=missing):
        getattr(sim, missing)
