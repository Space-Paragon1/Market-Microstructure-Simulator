"""Market-making strategies beyond the symmetric baseline."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from itertools import pairwise

from microbook import LimitOrderBook
from microbook.sim.metrics import imbalance
from microbook.sim.strategy import TwoSidedQuoter

Quotes = tuple[float | None, float | None, int, int]


@dataclass
class AdaptiveConfig:
    """Parameters of [`AdaptiveMarketMaker`][microbook.sim.AdaptiveMarketMaker]."""

    tick_size: float | None = None
    """Quoting unit, in price; `None` uses the book's tick. The other `*_ticks` and `*_k` settings are in this unit."""
    base_half_spread_ticks: float = 1.0
    """Half-spread before volatility widening."""
    size: int = 5
    """Shares quoted on each side."""
    tick_interval: int = 10
    """Minimum time between requotes."""
    latency: int = 0
    """Order-entry latency, in time units."""

    inv_target: int = 0
    """Inventory the quotes skew toward."""
    inv_limit: int = 25
    """Stop quoting the side that would take |inventory| beyond this many shares."""
    inv_k: float = 0.08
    """Quote shift per share of inventory away from `inv_target`."""
    max_skew_ticks: float = 6.0
    """Cap on the combined inventory and imbalance shift."""

    vol_window: int = 30
    """Refreshes in the volatility estimate (mean absolute mid change per refresh)."""
    vol_k: float = 3.0
    """Half-spread widening per unit of the volatility estimate."""

    imb_k: float = 2.0
    """Shift toward the heavier side of the top-3 book at full imbalance."""


class AdaptiveMarketMaker(TwoSidedQuoter):
    """Heuristic market maker with three controls:

    * **volatility-aware spread** — the half-spread widens with the mean
      absolute mid change over the last ``vol_window`` refreshes;
    * **inventory skew** — both quotes shift *against* the position
      (long -> lower, to sell; short -> higher, to buy), plus a hard limit;
    * **imbalance lean** — both quotes shift *toward* the heavier side of the
      top-3 book (bid-heavy -> higher), anticipating the next price move.

    Skews shift the quote *centre*; they never change the spread width, so the
    bid stays strictly below the ask.
    """

    def __init__(self, cfg: AdaptiveConfig | None = None, name: str = "amm") -> None:
        cfg = cfg or AdaptiveConfig()
        super().__init__(name, tick_interval=cfg.tick_interval, latency=cfg.latency)
        self.cfg = cfg
        self._mid_hist: deque[float] = deque(maxlen=max(2, cfg.vol_window))

    def _vol_proxy(self) -> float:
        h = self._mid_hist
        if len(h) < 2:
            return 0.0
        return sum(abs(b - a) for a, b in pairwise(h)) / (len(h) - 1)

    def compute_quotes(self, now: int, lob: LimitOrderBook) -> Quotes | None:
        """Volatility-widened quotes around the mid, shifted against inventory and toward the heavier book side."""
        mid = lob.midprice()
        if mid is None:
            return None
        cfg = self.cfg
        self._mid_hist.append(mid)
        q = cfg.tick_size or lob.tick_size

        half = (cfg.base_half_spread_ticks + cfg.vol_k * self._vol_proxy() / q) * q

        inv = self.portfolio.position
        im = imbalance(lob, levels=3) or 0.0
        shift_down = cfg.inv_k * (inv - cfg.inv_target) - cfg.imb_k * im
        shift_down = max(-cfg.max_skew_ticks, min(cfg.max_skew_ticks, shift_down))
        center = mid - shift_down * q

        bid = center - half if inv < cfg.inv_limit else None
        ask = center + half if inv > -cfg.inv_limit else None
        return bid, ask, cfg.size, cfg.size


@dataclass
class AvellanedaStoikovConfig:
    """Parameters of [`AvellanedaStoikovMarketMaker`][microbook.sim.AvellanedaStoikovMarketMaker]."""

    gamma: float = 0.1
    """Risk aversion γ."""
    k: float = 100.0
    """Fill-intensity decay: λ(δ) = A·exp(−kδ), with δ in price units."""
    horizon: int = 10_000
    """Terminal time T of the finite-horizon form."""
    rolling_tau: int | None = None
    """If set, a constant time to horizon τ used instead of T − t: the stationary "rolling horizon" variant, whose
    skew does not fade."""
    sigma: float | None = None
    """Mid volatility per √(time unit); `None` estimates it online from sampled mids."""
    vol_window: int = 50
    """Mid samples in the online volatility estimate."""
    size: int = 5
    """Shares quoted on each side."""
    tick_interval: int = 10
    """Minimum time between requotes."""
    inv_limit: int = 50
    """Stop quoting the side that would take |inventory| beyond this many shares."""
    min_half_spread_ticks: float = 0.5
    """Lower bound on the half-spread, in ticks."""
    latency: int = 0
    """Order-entry latency, in time units."""


class AvellanedaStoikovMarketMaker(TwoSidedQuoter):
    """Avellaneda & Stoikov (2008), *High-frequency trading in a limit order book*.

    With inventory ``q``, mid ``s``, volatility ``sigma`` and time to horizon
    ``tau = T - t``, the optimal quotes are centred on the reservation price::

        r     = s - q * gamma * sigma^2 * tau
        delta = gamma * sigma^2 * tau + (2 / gamma) * ln(1 + gamma / k)    # total spread

    so inventory risk is managed by moving the centre (not by widening). In
    the finite-horizon form the skew fades as ``t -> T``; with
    ``rolling_tau`` set, ``tau`` is held constant instead.
    """

    def __init__(self, cfg: AvellanedaStoikovConfig | None = None, name: str = "as") -> None:
        cfg = cfg or AvellanedaStoikovConfig()
        if cfg.gamma <= 0 or cfg.k <= 0:
            raise ValueError("gamma and k must be positive")
        super().__init__(name, tick_interval=cfg.tick_interval, latency=cfg.latency)
        self.cfg = cfg
        self._samples: deque[tuple[int, float]] = deque(maxlen=max(2, cfg.vol_window))

    def sigma(self) -> float | None:
        """Configured sigma, or realized volatility per sqrt(time unit) of sampled mids."""
        if self.cfg.sigma is not None:
            return self.cfg.sigma
        s = self._samples
        if len(s) < 3:
            return None
        pts = list(s)
        sq = sum((b[1] - a[1]) ** 2 for a, b in pairwise(pts))
        dt = pts[-1][0] - pts[0][0]
        return math.sqrt(sq / dt) if dt > 0 else None

    def tau(self, now: int) -> int:
        """Time left to the horizon, ``T - t``, or the constant ``rolling_tau`` if set."""
        if self.cfg.rolling_tau is not None:
            return self.cfg.rolling_tau
        return max(self.cfg.horizon - now, 0)

    def reservation_price(self, mid: float, inventory: int, now: int, sigma: float) -> float:
        """Reservation price ``r = mid - q * gamma * sigma^2 * tau``."""
        return mid - inventory * self.cfg.gamma * sigma**2 * self.tau(now)

    def optimal_spread(self, now: int, sigma: float) -> float:
        """Optimal total spread ``gamma * sigma^2 * tau + (2 / gamma) * ln(1 + gamma / k)``."""
        g, k = self.cfg.gamma, self.cfg.k
        return g * sigma**2 * self.tau(now) + (2.0 / g) * math.log1p(g / k)

    def compute_quotes(self, now: int, lob: LimitOrderBook) -> Quotes | None:
        """Quotes around the reservation price, at least ``min_half_spread_ticks`` from it on each side."""
        mid = lob.midprice()
        if mid is None:
            return None
        cfg = self.cfg
        self._samples.append((now, mid))
        sigma = self.sigma() or 0.0
        inv = self.portfolio.position

        r = self.reservation_price(mid, inv, now, sigma)
        half = max(self.optimal_spread(now, sigma) / 2.0, cfg.min_half_spread_ticks * lob.tick_size)
        bid = r - half if inv < cfg.inv_limit else None
        ask = r + half if inv > -cfg.inv_limit else None
        return bid, ask, cfg.size, cfg.size
