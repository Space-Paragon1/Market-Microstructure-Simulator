"""Ready-made market environments for experiments."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from microbook import LimitOrderBook, STPMode
from microbook.stylized import MetaorderRecord

from .agents import (
    FundamentalValue,
    HawkesConfig,
    InformedConfig,
    InformedTrader,
    MetaorderConfig,
    MetaorderTrader,
    NoiseConfig,
    NoiseTrader,
)
from .simulator import MarketSimulator
from .strategy import Strategy


@dataclass
class MarketConfig:
    """A noise + informed-flow market around a latent random-walk fundamental.

    The defaults are the simple v0.2 market (Poisson flow, fixed-size informed
    trades). [`realistic()`][microbook.sim.MarketConfig.realistic] returns the calibrated preset that reproduces
    the stylized facts of real markets (see ``examples/stylized_facts.py``).
    """

    seed: int = 0
    """Seed of the fundamental path and of every background agent's random stream."""
    tick_size: float = 0.01
    """Tick size of the book."""
    start_price: float = 100.0
    """Initial fundamental value."""
    fundamental_vol: float = 0.005
    """Standard deviation of the fundamental's change per step, in price units (on average, with stochastic
    volatility)."""
    jump_rate: float = 0.0
    """Probability of a fundamental jump per step."""
    jump_size: float = 0.0
    """Size of each jump, up or down with equal probability, in price units."""
    vol_of_vol: float = 0.0
    """Volatility of log-volatility. Above 0, the fundamental's volatility is stochastic."""
    vol_persistence: float = 0.999
    """Per-step persistence of log-volatility (its AR(1) coefficient)."""
    noise: NoiseConfig = field(default_factory=NoiseConfig)
    """The noise-trader population."""
    informed: InformedConfig | None = field(default_factory=InformedConfig)
    """The informed trader; `None` for none."""
    metaorders: MetaorderConfig | None = None
    """Institutional metaorder flow; `None` for none."""
    snapshot_every: int = 10
    """Time between `SNAPSHOT` events, which sample the book and PnL and call every strategy's `on_tick`."""
    record_snapshots: bool = False
    """Keep an L2 snapshot for every `SNAPSHOT` (memory-heavy on long runs)."""

    @classmethod
    def realistic(cls, seed: int = 0, **overrides: Any) -> MarketConfig:
        """Calibrated market with the stylized facts of real markets.

        Compared with the defaults it adds stochastic volatility in the
        fundamental, self-exciting (Hawkes) noise market orders, metaorder
        splitting, and arbitrage capital that scales with the mispricing. That
        last change removes the strong short-horizon momentum of the simple
        market (lag-1 autocorrelation of 100-step returns ~0.5 -> ~0).

        Metaorders are split into many small children (2 shares, one per step),
        so one metaorder spans many trades: that is what gives order signs
        their long memory and lets a metaorder move the price faster than
        arbitrage pulls it back.

        Calibration on seeds 1-8, 200k steps each (``examples/stylized_facts.py``):
        Hill tail index ~2.7, excess kurtosis ~40 / 4 / 1.6 at 10 / 100 /
        1000-step horizons, |return| autocorrelation decaying over ~1000
        steps, order-sign autocorrelation ~ lag^-0.5, and metaorder impact
        ~ 0.5 sigma sqrt(Q/V). Checked on held-out seeds 11-18.
        """
        base = cls(
            seed=seed,
            vol_of_vol=0.02,
            vol_persistence=0.999,
            noise=replace(NoiseConfig(), market_rate=0.03, cancel_prob=0.03, market_hawkes=HawkesConfig(branching=0.8)),
            informed=InformedConfig(rate=0.3, qty=2, qty_per_tick=20),
            metaorders=MetaorderConfig(rate=0.03, size_alpha=1.4, child_qty=2, child_rate=1.0),
        )
        return replace(base, **overrides)


@dataclass
class Market:
    """A built market: the simulator, the fundamental value and the background agents' names."""

    sim: MarketSimulator
    """The simulator, holding the background agents and your strategies."""
    fundamental: FundamentalValue
    """The latent value the agents trade around."""
    background: list[str]
    """Names of the background agents."""

    def run(self, until: int) -> MarketSimulator:
        """Run the simulation up to time ``until`` and return the simulator."""
        self.sim.run(until)
        return self.sim

    @property
    def metaorders(self) -> list[MetaorderRecord]:
        """Completed background metaorders (empty unless ``MarketConfig.metaorders`` is set)."""
        out: list[MetaorderRecord] = []
        for s in self.sim.strategies:
            if isinstance(s, MetaorderTrader) and s.name in self.background:
                out.extend(s.completed)
        return out


def build_market(cfg: MarketConfig, strategies: Sequence[Strategy] = (), *, horizon: int) -> Market:
    """Assemble a simulator with background agents plus ``strategies``.

    The fundamental path and the agents' arrival streams depend only on
    ``cfg.seed``, so runs with different ``strategies`` see the same exogenous
    flow (common random numbers) and can be compared fairly.
    """
    fv = FundamentalValue(
        cfg.start_price,
        cfg.fundamental_vol,
        jump_rate=cfg.jump_rate,
        jump_size=cfg.jump_size,
        vol_of_vol=cfg.vol_of_vol,
        vol_persistence=cfg.vol_persistence,
        seed=cfg.seed,
    )
    background: list[Strategy] = [NoiseTrader(cfg.noise, fv, seed=cfg.seed)]
    if cfg.informed is not None:
        background.append(InformedTrader(cfg.informed, fv, seed=cfg.seed))
    if cfg.metaorders is not None:
        background.append(MetaorderTrader(cfg.metaorders, seed=cfg.seed))
    lob = LimitOrderBook(cfg.tick_size, stp=STPMode.CANCEL_RESTING)
    sim = MarketSimulator(lob, [*background, *strategies], record_snapshots=cfg.record_snapshots)
    sim.schedule_snapshots(0, horizon, cfg.snapshot_every)
    return Market(sim, fv, [s.name for s in background])
