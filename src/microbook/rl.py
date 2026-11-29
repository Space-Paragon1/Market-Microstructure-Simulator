"""Market making as a reinforcement-learning problem (a Gymnasium environment).

Install the optional dependency with ``pip install "microstructure-sim[rl]"``.

[`MarketMakingEnv`][microbook.rl.MarketMakingEnv] puts one learning agent into the closed-loop market of
[`build_market()`][microbook.sim.build_market]. Every ``decision_interval`` time steps the
agent chooses where to quote; the market then runs until the next decision.

Action
    ``MultiDiscrete([max_offset + 1, max_offset + 1])``: for the bid and the
    ask, how many ticks behind the most aggressive passive price to quote
    (0 = as close to the mid as the grid allows without crossing). Quotes are
    post-only, unchanged quotes keep their queue position, and the side that
    would push ``|inventory|`` past ``inv_limit`` is not quoted.

Observation (``float32``, shape ``(6,)``)
    ======  ==================================================================
    0       inventory / ``inv_limit``
    1       spread, in ticks
    2       depth imbalance of the top 3 levels, in [-1, 1]
    3       mid change over the last interval, in ticks
    4       mean absolute mid change per interval over the last 20, in ticks
    5       fraction of the episode remaining
    ======  ==================================================================

Reward
    The change in mark-to-mid PnL over the interval minus
    ``inventory_penalty * inventory**2``, divided by the tick size (so a reward
    of 1 is one tick on one share). The episode ends after ``horizon`` steps.

Each ``reset`` draws a fresh market seed from the environment's RNG, so
``reset(seed=s)`` makes a whole episode reproducible.
"""

from __future__ import annotations

from collections import deque
from dataclasses import replace
from typing import Any

try:
    import gymnasium as gym
    import numpy as np
    import numpy.typing as npt
    from gymnasium import spaces
except ImportError as exc:  # pragma: no cover
    raise ImportError('microbook.rl needs gymnasium: pip install "microstructure-sim[rl]"') from exc

from .book import LimitOrderBook
from .sim.metrics import imbalance
from .sim.scenarios import Market, MarketConfig, build_market
from .sim.strategy import Action, TwoSidedQuoter

__all__ = ["MarketMakingEnv"]

Obs = npt.NDArray[np.float32]
Act = npt.NDArray[np.int64]


class _AgentQuoter(TwoSidedQuoter):
    """Quotes the offsets the environment last chose, once per decision."""

    def __init__(self, *, size: int, inv_limit: int, latency: int, interval: int, first_decision: int) -> None:
        super().__init__("agent", tick_interval=1, latency=latency)
        self.size = size
        self.inv_limit = inv_limit
        self.interval = interval
        self.first_decision = first_decision
        self.offsets: tuple[int, int] | None = None

    def on_start(self, now: int, lob: LimitOrderBook) -> list[Action]:
        # one step after each decision time, so the environment sets the offsets first
        return [Action.timer(self.first_decision + 1)]

    def on_tick(self, now: int, lob: LimitOrderBook) -> list[Action]:
        return []  # decisions are driven by on_timer

    def on_timer(self, now: int, lob: LimitOrderBook) -> list[Action]:
        actions = [Action.timer(now + self.interval)]
        mid = lob.midprice()
        if self.offsets is None or mid is None:
            return actions
        tick = lob.tick_size
        inv = self.portfolio.position
        b, a = self.offsets
        bid = mid - (b + 0.5) * tick if inv < self.inv_limit else None
        ask = mid + (a + 0.5) * tick if inv > -self.inv_limit else None
        return actions + self.requote(now, lob, bid, ask, self.size, self.size)


class MarketMakingEnv(gym.Env[Obs, Act]):
    """Gymnasium environment: quote in the closed-loop market (see module docstring)."""

    metadata: dict[str, Any] = {"render_modes": ["ansi"]}  # noqa: RUF012 (gymnasium declares it per instance)
    """Gymnasium metadata: the supported render modes."""

    def __init__(
        self,
        market: MarketConfig | None = None,
        *,
        horizon: int = 5_000,
        decision_interval: int = 10,
        warmup: int = 200,
        max_offset: int = 5,
        size: int = 5,
        inv_limit: int = 50,
        inventory_penalty: float = 0.0,
        latency: int = 0,
        render_mode: str | None = None,
    ) -> None:
        if horizon <= 0 or decision_interval <= 0 or warmup < 0 or max_offset < 0:
            raise ValueError("horizon and decision_interval must be positive; warmup and max_offset >= 0")
        if size <= 0 or inv_limit <= 0 or inventory_penalty < 0 or latency < 0:
            raise ValueError("size and inv_limit must be positive; inventory_penalty and latency >= 0")
        if render_mode is not None and render_mode not in self.metadata["render_modes"]:
            raise ValueError(f"unsupported render_mode {render_mode!r}")
        self.market_config = market if market is not None else MarketConfig()
        self.horizon = horizon
        self.decision_interval = decision_interval
        self.warmup = warmup
        self.size = size
        self.inv_limit = inv_limit
        self.inventory_penalty = inventory_penalty
        self.latency = latency
        self.render_mode = render_mode

        self.action_space = spaces.MultiDiscrete([max_offset + 1, max_offset + 1])
        # generous finite bounds; observations are clipped to them
        self._obs_low = np.array([-2.0, 0.0, -1.0, -100.0, 0.0, 0.0], dtype=np.float32)
        self._obs_high = np.array([2.0, 100.0, 1.0, 100.0, 100.0, 1.0], dtype=np.float32)
        self.observation_space = spaces.Box(self._obs_low, self._obs_high, dtype=np.float32)

        self.market: Market | None = None
        self._agent: _AgentQuoter | None = None
        self._t = 0
        self._last_mid = 0.0
        self._last_pnl = 0.0
        self._last_move = 0.0
        self._moves: deque[float] = deque(maxlen=20)

    # --- gymnasium API --------------------------------------------------------

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> tuple[Obs, dict[str, Any]]:
        """Start an episode in a fresh market; returns the first observation and an info dict."""
        super().reset(seed=seed)
        cfg = replace(self.market_config, seed=int(self.np_random.integers(2**31)))
        self._agent = _AgentQuoter(
            size=self.size,
            inv_limit=self.inv_limit,
            latency=self.latency,
            interval=self.decision_interval,
            first_decision=self.warmup,
        )
        self.market = build_market(cfg, [self._agent], horizon=self.warmup + self.horizon)
        self.market.run(self.warmup)
        self._t = self.warmup
        self._last_mid = self._mid(cfg.start_price)
        self._last_pnl = 0.0
        self._last_move = 0.0
        self._moves.clear()
        return self._obs(), self._info()

    def step(self, action: Act) -> tuple[Obs, float, bool, bool, dict[str, Any]]:
        """Quote at the chosen offsets for one decision interval.

        Returns ``(observation, reward, terminated, truncated, info)``.
        """
        if self.market is None or self._agent is None:
            raise RuntimeError("call reset() before step()")
        lob = self.market.sim.lob
        self._agent.offsets = (int(action[0]), int(action[1]))
        self._t += self.decision_interval
        self.market.run(self._t)

        mid = self._mid(self._last_mid)
        self._last_move = (mid - self._last_mid) / lob.tick_size
        self._moves.append(abs(self._last_move))
        self._last_mid = mid
        pnl = self._agent.portfolio.total_pnl(mid)
        inv = self._agent.portfolio.position
        reward = (pnl - self._last_pnl - self.inventory_penalty * inv * inv) / lob.tick_size
        self._last_pnl = pnl
        terminated = self._t >= self.warmup + self.horizon
        return self._obs(), float(reward), terminated, False, self._info()

    def render(self) -> str | None:
        """A one-line text summary when ``render_mode`` is ``"ansi"``, otherwise ``None``."""
        if self.render_mode != "ansi" or self._agent is None:
            return None
        info = self._info()
        return f"t={info['t']} mid={info['mid']:.2f} inventory={info['inventory']} pnl={info['pnl']:.2f}"

    # --- helpers --------------------------------------------------------------

    def _mid(self, fallback: float) -> float:
        assert self.market is not None
        mid = self.market.sim.lob.midprice()
        return mid if mid is not None else fallback

    def _obs(self) -> Obs:
        assert self.market is not None
        assert self._agent is not None
        lob = self.market.sim.lob
        spread = lob.spread()
        raw = np.array(
            [
                self._agent.portfolio.position / self.inv_limit,
                spread / lob.tick_size if spread is not None else 0.0,
                imbalance(lob, levels=3) or 0.0,
                self._last_move,
                sum(self._moves) / len(self._moves) if self._moves else 0.0,
                (self.warmup + self.horizon - self._t) / self.horizon,
            ],
            dtype=np.float32,
        )
        return np.clip(raw, self._obs_low, self._obs_high)

    def _info(self) -> dict[str, Any]:
        assert self._agent is not None
        p = self._agent.portfolio
        return {"t": self._t, "mid": self._last_mid, "inventory": p.position, "pnl": self._last_pnl, "volume": p.volume}
