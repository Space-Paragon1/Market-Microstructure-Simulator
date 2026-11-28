"""Backend of the browser demo: one market-maker run, returned as JSON.

The page (``index.html``) runs this module in the browser with Pyodide, inside
a Web Worker. It is plain Python, so it also runs locally::

    python docs/demo/demo.py                                   # default settings
    python docs/demo/demo.py '{"market": "realistic", "latency": 20}'
"""

from __future__ import annotations

import json
import math
import sys
import time
from dataclasses import replace
from typing import Any

from microbook import __version__
from microbook.sim import (
    AdaptiveMarketMaker,
    AdaptiveMMConfig,
    AvellanedaStoikovConfig,
    AvellanedaStoikovMarketMaker,
    MarketConfig,
    MarketMaker,
    Strategy,
    build_market,
    strategy_report,
)

TICK = 0.01
MARKOUT_HORIZONS = (1, 2, 5, 10, 20, 50, 100, 200, 500)
POINTS = 500  # samples per time series sent to the page
DEFAULTS: dict[str, Any] = {
    "market": "simple",  # "simple" | "realistic"
    "strategy": "adaptive",  # "symmetric" | "adaptive" | "avellaneda"
    "latency": 0,  # steps between sending an order and the book receiving it
    "informed": 0.4,  # informed-trader arrivals per step (0 = none)
    "seed": 1,
    "horizon": 20_000,
}
LIMITS = {"latency": (0, 200), "informed": (0.0, 2.0), "seed": (0, 1_000_000), "horizon": (1_000, 200_000)}


def make_strategy(kind: str, latency: int, horizon: int) -> Strategy:
    """The three market makers of ``examples/compare_market_makers.py``, same settings."""
    if kind == "symmetric":
        return MarketMaker("mm", half_spread_ticks=1, size=5, tick_interval=10, latency=latency)
    if kind == "adaptive":
        cfg = AdaptiveMMConfig(
            base_half_spread_ticks=0.5,
            size=5,
            tick_interval=10,
            inv_k=0.3,
            inv_limit=50,
            vol_k=1.0,
            imb_k=1.0,
            latency=latency,
        )
        return AdaptiveMarketMaker(cfg, name="mm")
    if kind == "avellaneda":
        cfg_as = AvellanedaStoikovConfig(
            gamma=2.0, k=200, rolling_tau=2000, horizon=horizon, size=5, tick_interval=10, inv_limit=50, latency=latency
        )
        return AvellanedaStoikovMarketMaker(cfg_as, name="mm")
    raise ValueError(f"unknown strategy {kind!r}")


def clean(x: float | None) -> float | None:
    """JSON has no NaN: send missing values as null."""
    return None if x is None or math.isnan(x) or math.isinf(x) else x


def to_ticks(price: float | None) -> float | None:
    return clean(price / TICK) if price is not None else None


def parse(params: dict[str, Any]) -> dict[str, Any]:
    p = {**DEFAULTS, **params}
    if p["market"] not in ("simple", "realistic"):
        raise ValueError(f"unknown market {p['market']!r}")
    for key, (lo, hi) in LIMITS.items():
        p[key] = min(hi, max(lo, type(lo)(p[key])))
    return p


def run(params: dict[str, Any]) -> dict[str, Any]:
    p = parse(params)
    horizon = p["horizon"]
    base = MarketConfig.realistic(seed=p["seed"]) if p["market"] == "realistic" else MarketConfig(seed=p["seed"])
    informed = replace(base.informed, rate=p["informed"]) if p["informed"] > 0 and base.informed else None
    cfg = replace(base, informed=informed, snapshot_every=max(1, horizon // POINTS))
    strat = make_strategy(p["strategy"], p["latency"], horizon)

    t0 = time.perf_counter()
    mkt = build_market(cfg, [strat], horizon=horizon)
    sim = mkt.run(horizon)
    elapsed = time.perf_counter() - t0

    res = sim.result
    ts = res.pnl_t
    row = strategy_report(sim, [strat.name], horizons=MARKOUT_HORIZONS)[strat.name]
    return {
        "params": p,
        "version": __version__,
        "t": ts,
        "mid": [clean(res.mid_at(t)) for t in ts],
        "fundamental": [mkt.fundamental.at(t) for t in ts],
        "pnl": [clean(x) for x in res.pnl_series[strat.name]],
        "inventory": res.inventory_series[strat.name],
        "markouts": [[h, to_ticks(row[f"markout_{h}"])] for h in MARKOUT_HORIZONS],
        "summary": {
            "pnl": clean(row["final"]),
            "volume": row["volume"],
            "spread_capture_ticks": to_ticks(row["spread_capture"]),
            "markout_500_ticks": to_ticks(row["markout_500"]),
            "max_abs_inventory": clean(row["max_abs_inventory"]),
            "max_drawdown": clean(row["max_drawdown"]),
            "sharpe": clean(row["sharpe"]),
            "maker_share": clean(row["maker_share"]),
            "market_volume": sum(f.qty for f in res.fills),
            "events": sim.events_processed,
            "seconds": elapsed,
        },
    }


def run_json(params: str) -> str:
    """Entry point for the page: JSON in, JSON out."""
    return json.dumps(run(json.loads(params)), allow_nan=False)


if __name__ == "__main__":
    out = run(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {})
    print(json.dumps({"params": out["params"], **out["summary"]}, indent=2))
    assert len(out["t"]) == len(out["pnl"]) == len(out["mid"]) > 100
