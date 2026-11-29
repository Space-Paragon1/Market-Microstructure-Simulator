"""Replay historical order-book data through the matching engine.

The input is order-by-order (L3) data in the LOBSTER format (lobsterdata.com),
the standard academic reconstruction of NASDAQ TotalView-ITCH: a *message* file
with one row per book event and an *orderbook* file with the top ``N`` price
levels after each message.

Replaying a day does two things:

* **Reconstruction.** [`check_reconstruction()`][microbook.replay.check_reconstruction] rebuilds the book message by
  message and compares it with the exchange's own snapshots. It is a direct
  test of the engine's price-time priority against real exchange behaviour.
* **Strategy backtests.** [`build_replay()`][microbook.replay.build_replay] puts a
  [`HistoricalFlow`][microbook.replay.HistoricalFlow] agent into a
  [`MarketSimulator`][microbook.sim.MarketSimulator], so any
  [`Strategy`][microbook.sim.Strategy] (with its latency, timers and analytics) can
  trade against the historical order flow.

How messages become book operations
-----------------------------------

====================  =========================================================
LOBSTER event         Replayed as
====================  =========================================================
1 new limit order     a GTC limit order
2 partial cancel      ``reduce`` (cancel-by-size, keeps priority)
3 deletion            cancel
4 visible execution   an IOC from the *aggressor's* side at the execution price,
                      so it matches by price-time priority and can hit a
                      strategy's order that is ahead in the queue
5 hidden execution    nothing (hidden liquidity is not in the visible book)
6 auction cross       nothing
7 trading halt        nothing
====================  =========================================================

Orders resting before the first message are unknown individually: the book is
seeded with one aggregate order per price level from the first snapshot, and
later messages about such orders act on that level's aggregate.

Backtest assumptions
--------------------

The historical flow does not react to the strategy (no market impact
feedback), and the recorded book is kept intact around the strategy's orders:

* when a replayed execution fills a strategy's order ahead of the historical
  order it hit, that historical order is reduced by the same amount, so the
  strategy is filled exactly when history reaches its place in the queue;
* when a new historical limit order crosses a strategy's quote on arrival (in
  history it rested), the strategy keeps the fill and the order's resting
  size is restored.

With these rules a passive strategy whose orders are small next to the
historical ones leaves the recorded book exactly as it was (tested). The
replay becomes counterfactual when a strategy takes liquidity, or when its
quote swallows a whole incoming order, which then never rests; the
``stats`` of [`HistoricalFlow`][microbook.replay.HistoricalFlow] count both (``unfilled_execution_qty``,
``rejected``).
"""

from __future__ import annotations

import csv
import math
import os
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from itertools import pairwise
from typing import NamedTuple

from .book import LimitOrderBook
from .order import Order
from .sim.events import EventType
from .sim.simulator import MarketSimulator
from .sim.strategy import Action, Strategy
from .types import ExecutionReport, Fill, OrderStatus, Side, STPMode, TimeInForce

__all__ = [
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
]

PRICE_SCALE = 10_000.0  # LOBSTER prices are dollars x 10,000
_DUMMY_ASK = 9_999_999_999
_DUMMY_BID = -9_999_999_999

PathLike = str | os.PathLike[str]


class MessageType(IntEnum):
    """LOBSTER event types."""

    SUBMIT = 1
    CANCEL = 2  # partial cancellation
    DELETE = 3  # full deletion
    EXECUTE = 4  # execution of a visible limit order
    EXECUTE_HIDDEN = 5
    CROSS = 6  # auction trade
    HALT = 7


class Message(NamedTuple):
    """One row of a LOBSTER message file."""

    time: float
    """Seconds after midnight."""
    kind: int
    """Event type, a `MessageType` value."""
    order_id: int
    """Exchange order id."""
    size: int
    """Shares."""
    price: float
    """Price, in dollars."""
    direction: int
    """+1 for a buy limit order, -1 for a sell; for an execution, the side of the resting order."""


class BookSnapshot(NamedTuple):
    """Visible price levels, best first, as ``(price, size)``."""

    bids: tuple[tuple[float, int], ...]
    """Bid levels, best first, as `(price, size)`."""
    asks: tuple[tuple[float, int], ...]
    """Ask levels, best first, as `(price, size)`."""


@dataclass(frozen=True)
class LobsterDay:
    """A replayable day: the book before ``messages[0]`` and the book after each message."""

    messages: list[Message]
    """The day's messages, in order."""
    initial_book: BookSnapshot
    """The book before the first message."""
    snapshots: list[BookSnapshot]
    """The book after each message: `snapshots[i]` follows `messages[i]`."""

    @property
    def levels(self) -> int:
        """Number of price levels per side the snapshots carry."""
        return max((max(len(s.bids), len(s.asks)) for s in self.snapshots), default=0)


# --------------------------------------------------------------------------- #
# LOBSTER files                                                               #
# --------------------------------------------------------------------------- #


def read_lobster_messages(path: PathLike, *, price_scale: float = PRICE_SCALE) -> list[Message]:
    """Parse a LOBSTER message file (``*_message_N.csv``; no header)."""
    out: list[Message] = []
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if not row:
                continue
            out.append(
                Message(float(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]) / price_scale, int(row[5]))
            )
    return out


def read_lobster_orderbook(path: PathLike, *, price_scale: float = PRICE_SCALE) -> list[BookSnapshot]:
    """Parse a LOBSTER orderbook file (``*_orderbook_N.csv``; no header).

    Each row holds ``ask price, ask size, bid price, bid size`` for levels
    1..N. Empty levels (LOBSTER's dummy prices, or size 0) are dropped.
    """
    out: list[BookSnapshot] = []
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if not row:
                continue
            vals = [int(x) for x in row]
            if len(vals) % 4:
                raise ValueError(f"orderbook row has {len(vals)} columns, expected a multiple of 4")
            asks: list[tuple[float, int]] = []
            bids: list[tuple[float, int]] = []
            for i in range(0, len(vals), 4):
                ap, asz, bp, bsz = vals[i : i + 4]
                if asz > 0 and ap != _DUMMY_ASK:
                    asks.append((ap / price_scale, asz))
                if bsz > 0 and bp != _DUMMY_BID:
                    bids.append((bp / price_scale, bsz))
            out.append(BookSnapshot(tuple(bids), tuple(asks)))
    return out


def load_lobster(
    message_path: PathLike,
    orderbook_path: PathLike,
    *,
    price_scale: float = PRICE_SCALE,
    max_messages: int | None = None,
) -> LobsterDay:
    """Load a LOBSTER message/orderbook pair as a [`LobsterDay`][microbook.replay.LobsterDay].

    The book after the first message seeds the replay, which then starts at
    the second message (the orders resting at the open are not in the file).
    """
    messages = read_lobster_messages(message_path, price_scale=price_scale)
    snapshots = read_lobster_orderbook(orderbook_path, price_scale=price_scale)
    if len(messages) != len(snapshots):
        raise ValueError(f"{len(messages)} messages but {len(snapshots)} orderbook rows")
    if not messages:
        raise ValueError("empty LOBSTER files")
    if max_messages is not None:
        messages, snapshots = messages[: max_messages + 1], snapshots[: max_messages + 1]
    return LobsterDay(messages[1:], snapshots[0], snapshots[1:])


def write_lobster(
    day: LobsterDay,
    message_path: PathLike,
    orderbook_path: PathLike,
    *,
    levels: int | None = None,
    price_scale: float = PRICE_SCALE,
) -> None:
    """Write ``day.messages`` and ``day.snapshots`` in the LOBSTER file format."""
    n = levels if levels is not None else day.levels
    with open(message_path, "w", newline="") as f:
        w = csv.writer(f)
        for m in day.messages:
            w.writerow([f"{m.time:.9f}", m.kind, m.order_id, m.size, round(m.price * price_scale), m.direction])
    with open(orderbook_path, "w", newline="") as f:
        w = csv.writer(f)
        for s in day.snapshots:
            row: list[int] = []
            for i in range(n):
                ap, asz = (round(s.asks[i][0] * price_scale), s.asks[i][1]) if i < len(s.asks) else (_DUMMY_ASK, 0)
                bp, bsz = (round(s.bids[i][0] * price_scale), s.bids[i][1]) if i < len(s.bids) else (_DUMMY_BID, 0)
                row += [ap, asz, bp, bsz]
            w.writerow(row)


# --------------------------------------------------------------------------- #
# Replay agent                                                                #
# --------------------------------------------------------------------------- #


class HistoricalFlow(Strategy):
    """Replays historical messages into a [`MarketSimulator`][microbook.sim.MarketSimulator].

    Message times map onto the integer clock as
    ``1 + round((time - first_time) / time_unit)`` (``time_unit`` in seconds,
    default 1 ms), so strategy latencies, timers and snapshot intervals are in
    the same unit. Messages that share a clock tick are applied in file order.

    ``stats`` counts replayed message types plus ``rejected`` (operations the
    book refused, e.g. a cancel for an order a strategy already consumed) and
    ``unfilled_execution_qty`` (historical executions that found less
    liquidity than recorded). Both are zero for an exact reconstruction.
    """

    same_time_timers = True

    def __init__(
        self,
        messages: Sequence[Message],
        *,
        initial_book: BookSnapshot | None = None,
        tick_size: float = 0.01,
        time_unit: float = 1e-3,
        name: str = "hist",
    ) -> None:
        super().__init__(name)
        if time_unit <= 0 or not math.isfinite(time_unit):
            raise ValueError("time_unit must be positive")
        self.messages = list(messages)
        self.initial_book = initial_book
        self.tick_size = tick_size
        self.time_unit = time_unit
        self.t0 = self.messages[0].time if self.messages else 0.0
        self._times = [self.to_sim_time(m.time) for m in self.messages]
        if any(b < a for a, b in pairwise(self._times)):
            raise ValueError("messages must be in time order")
        self._next = 0
        self._prefix = f"{name}:"
        self._known: set[int] = set()  # order ids submitted during the replay
        self._ioc_target: dict[str, str] = {}  # replayed execution -> historical order it hit
        self._n_exec = 0
        self.stats: Counter[str] = Counter()

    # --- clock ----------------------------------------------------------------

    def to_sim_time(self, seconds: float) -> int:
        """Simulator time step of a LOBSTER timestamp (seconds after midnight)."""
        return 1 + round((seconds - self.t0) / self.time_unit)

    @property
    def horizon(self) -> int:
        """Simulation time of the last message."""
        return self._times[-1] if self._times else 0

    # --- translation (also used by check_reconstruction) ----------------------

    def _seed_id(self, side: Side, price: float) -> str:
        return f"{self._prefix}seed:{side.value[0]}{round(price / self.tick_size)}"

    def is_historical(self, order_id: str) -> bool:
        """Whether ``order_id`` belongs to the replayed history rather than to a strategy."""
        return order_id.startswith(self._prefix)

    def seed_actions(self, now: int) -> list[Action]:
        """One aggregate order per visible level of ``initial_book``."""
        if self.initial_book is None:
            return []
        actions: list[Action] = []
        for side, levels in ((Side.BUY, self.initial_book.bids), (Side.SELL, self.initial_book.asks)):
            for px, qty in levels:
                oid = self._seed_id(side, px)
                actions.append(Action.submit(Order.limit(oid, side, px, qty, ts=now, owner=oid), now))
        return actions

    def translate(self, m: Message, now: int) -> list[Action]:
        """Book operations for one message (see the module docstring)."""
        kind = m.kind
        try:
            self.stats[MessageType(kind).name.lower()] += 1
        except ValueError:
            self.stats["unknown"] += 1
            return []
        if kind > MessageType.EXECUTE:
            return []  # hidden executions, auction crosses and halts leave the visible book unchanged
        side = Side.BUY if m.direction > 0 else Side.SELL
        if kind == MessageType.SUBMIT:
            self._known.add(m.order_id)
            oid = f"{self._prefix}{m.order_id}"
            return [Action.submit(Order.limit(oid, side, m.price, m.size, ts=now, owner=oid), now)]

        known = m.order_id in self._known
        target = f"{self._prefix}{m.order_id}" if known else self._seed_id(side, m.price)
        if kind == MessageType.CANCEL:
            return [Action.reduce(target, now, m.size)]
        if kind == MessageType.DELETE:
            return [Action.cancel(target, now) if known else Action.reduce(target, now, m.size)]
        # EXECUTE: replay the aggressor, so the fill goes to whoever has priority
        self._n_exec += 1
        xid = f"{self._prefix}x{self._n_exec}"
        self._ioc_target[xid] = target
        ioc = Order.limit(xid, side.opposite, m.price, m.size, ts=now, tif=TimeInForce.IOC, owner=xid)
        return [Action.submit(ioc, now)]

    # --- strategy hooks -------------------------------------------------------

    def on_start(self, now: int, lob: LimitOrderBook) -> list[Action]:
        """Seed the book with the initial snapshot and schedule the first message."""
        actions = self.seed_actions(now)
        if self.messages:
            actions.append(Action.timer(self._times[0]))
        return actions

    def on_timer(self, now: int, lob: LimitOrderBook) -> list[Action]:
        """Apply the next historical message and schedule a wake-up for the one after."""
        # One message per wake-up, even when several share a clock tick: the
        # corrections issued in on_fill/on_report for message k must reach the
        # book before message k+1 (same_time_timers makes the next timer queue
        # behind them).
        i = self._next
        actions = self.translate(self.messages[i], now)
        self._next = i + 1
        if self._next < len(self.messages):
            actions.append(Action.timer(self._times[self._next]))
        return actions

    def on_fill(self, now: int, fill: Fill, side: Side, is_maker: bool, lob: LimitOrderBook) -> list[Action]:
        """When a replayed execution fills a strategy's order, shrink the historical order it was meant for."""
        if is_maker or self.is_historical(fill.maker_order_id):
            return []
        target = self._ioc_target.get(fill.taker_order_id)
        if target is None:
            return []
        # A replayed execution filled a strategy's order ahead of the historical
        # one; remove the same quantity from the historical order so the
        # historical book is preserved.
        return [Action.reduce(target, now, fill.qty)]

    def on_report(self, now: int, report: ExecutionReport) -> list[Action]:
        """Track execution outcomes and restore historical orders that crossed a strategy's quote."""
        if self._record(report) or not report.fills or report.resting_qty == 0:
            return []
        # A historical limit order crossed a strategy's quote on arrival (in history
        # it rested in full). The strategy keeps its fill; the order's resting size
        # is restored so the historical book is preserved. It was the newest order
        # at its price, so re-queueing it at the back keeps its priority.
        crossed = sum(f.qty for f in report.fills if not self.is_historical(f.maker_order_id))
        if not crossed:
            return []
        self.stats["crossed_strategy_qty"] += crossed
        return [Action.modify(report.order_id, now, new_qty=report.resting_qty + crossed)]

    def _record(self, report: ExecutionReport) -> bool:
        """Update ``stats``; returns whether ``report`` is for a replayed execution."""
        is_exec = self._ioc_target.pop(report.order_id, None) is not None
        if report.status is OrderStatus.REJECTED:
            self.stats["rejected"] += 1
        elif is_exec and report.canceled_qty:
            self.stats["unfilled_execution_qty"] += report.canceled_qty
        return is_exec


@dataclass
class Replay:
    """A simulator wired to replay one day (see [`build_replay()`][microbook.replay.build_replay])."""

    sim: MarketSimulator
    """The simulator, holding the historical flow and your strategies."""
    flow: HistoricalFlow
    """The agent that replays the historical messages."""

    def run(self, until: int | None = None) -> MarketSimulator:
        """Run to ``until`` (default: the last message)."""
        self.sim.run(self.flow.horizon if until is None else until)
        return self.sim


def build_replay(
    day: LobsterDay,
    strategies: Sequence[Strategy] = (),
    *,
    tick_size: float = 0.01,
    time_unit: float = 1e-3,
    snapshot_every: int = 100,
    record_snapshots: bool = False,
    name: str = "hist",
) -> Replay:
    """A simulator that replays ``day`` with ``strategies`` trading alongside.

    ``snapshot_every`` (in ``time_unit``s; default 100 ms) sets how often
    SNAPSHOT events fire, which drives ``on_tick`` and the PnL series.
    """
    flow = HistoricalFlow(
        day.messages, initial_book=day.initial_book, tick_size=tick_size, time_unit=time_unit, name=name
    )
    lob = LimitOrderBook(tick_size, stp=STPMode.CANCEL_RESTING)
    sim = MarketSimulator(lob, [flow, *strategies], record_snapshots=record_snapshots)
    sim.schedule_snapshots(0, flow.horizon, snapshot_every)
    return Replay(sim, flow)


# --------------------------------------------------------------------------- #
# Reconstruction check                                                        #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ReconstructionReport:
    """How closely the replayed book tracks the recorded snapshots."""

    messages: int
    """Number of messages replayed."""
    levels: int
    """Price levels per side compared."""
    top_of_book_match: float
    """Fraction of messages after which the best bid and ask (price and size) match."""
    depth_match: float
    """Fraction of messages after which all `levels` levels on both sides match."""
    first_mismatch: int | None
    """Index of the first message whose snapshot differs; `None` if all match."""
    rejected: int
    """Messages the engine rejected."""
    unfilled_execution_qty: int
    """Shares of historical executions that found less resting quantity than recorded."""


def _apply(lob: LimitOrderBook, a: Action) -> ExecutionReport | None:
    kw = a.kwargs
    if a.etype is EventType.SUBMIT:
        return lob.submit(kw["order"])
    if a.etype is EventType.CANCEL:
        lob.cancel(kw["order_id"])
        return None
    mod = kw["modify"]
    if "reduce_by" in mod:
        return lob.reduce(kw["order_id"], mod["reduce_by"])
    return lob.modify(kw["order_id"], **mod)


def check_reconstruction(
    day: LobsterDay, *, tick_size: float = 0.01, levels: int | None = None
) -> ReconstructionReport:
    """Rebuild the book from ``day.messages`` and compare it with ``day.snapshots``."""
    n_levels = levels if levels is not None else day.levels
    flow = HistoricalFlow(day.messages, initial_book=day.initial_book, tick_size=tick_size)
    lob = LimitOrderBook(tick_size, stp=STPMode.CANCEL_RESTING)
    for a in flow.seed_actions(0):
        _apply(lob, a)

    def ticks(levels_: Sequence[tuple[float, int]]) -> list[tuple[int, int]]:
        return [(round(p / tick_size), q) for p, q in levels_[:n_levels]]

    top = full = 0
    first: int | None = None
    for k, (m, snap) in enumerate(zip(day.messages, day.snapshots, strict=True)):
        for a in flow.translate(m, 0):
            report = _apply(lob, a)
            if report is not None:
                flow._record(report)
        depth = lob.depth(n_levels)
        got_b, got_a = ticks(depth["bids"]), ticks(depth["asks"])
        want_b, want_a = ticks(snap.bids), ticks(snap.asks)
        if got_b[:1] == want_b[:1] and got_a[:1] == want_a[:1]:
            top += 1
        if got_b == want_b and got_a == want_a:
            full += 1
        elif first is None:
            first = k
    n = len(day.messages)
    return ReconstructionReport(
        messages=n,
        levels=n_levels,
        top_of_book_match=top / n if n else math.nan,
        depth_match=full / n if n else math.nan,
        first_mismatch=first,
        rejected=flow.stats["rejected"],
        unfilled_execution_qty=flow.stats["unfilled_execution_qty"],
    )


# --------------------------------------------------------------------------- #
# Synthetic data                                                              #
# --------------------------------------------------------------------------- #


def synthetic_day(
    n_messages: int = 10_000,
    *,
    levels: int = 5,
    seed: int = 0,
    start_price: float = 100.0,
    tick_size: float = 0.01,
    start_time: float = 34_200.0,
) -> LobsterDay:
    """A LOBSTER-format day generated by a small FIFO reference model.

    Useful for trying the replay pipeline without licensed data, and as a test
    oracle: the generator keeps its own order queues (it does not use
    [`LimitOrderBook`][microbook.LimitOrderBook]), so
    [`check_reconstruction()`][microbook.replay.check_reconstruction] on its
    output must match exactly. Orders rest at the open on the first ``levels``
    levels and are not in the message stream, like a real file that starts
    mid-session.
    """
    if n_messages < 1 or levels < 1:
        raise ValueError("n_messages and levels must be positive")
    rng = random.Random(f"{seed}/synthetic_day")
    decimals = max(0, -math.floor(math.log10(tick_size) + 1e-9))
    queues: dict[int, dict[int, list[list[int]]]] = {1: {}, -1: {}}  # direction -> tick -> FIFO [id, qty]
    where: dict[int, tuple[int, int]] = {}  # order id -> (direction, tick)
    live: list[int] = []
    pos: dict[int, int] = {}

    def px(tick: int) -> float:
        return round(tick * tick_size, decimals)

    def add(oid: int, d: int, tick: int, qty: int) -> None:
        queues[d].setdefault(tick, []).append([oid, qty])
        where[oid] = (d, tick)
        pos[oid] = len(live)
        live.append(oid)

    def drop(oid: int) -> None:
        d, tick = where.pop(oid)
        q = queues[d][tick]
        q[:] = [e for e in q if e[0] != oid]
        if not q:
            del queues[d][tick]
        i = pos.pop(oid)
        last = live.pop()
        if last != oid:
            live[i] = last
            pos[last] = i

    def best(d: int) -> int | None:
        q = queues[d]
        if not q:
            return None
        return max(q) if d == 1 else min(q)

    def snapshot() -> BookSnapshot:
        def side(d: int) -> tuple[tuple[float, int], ...]:
            ticks = sorted(queues[d], reverse=d == 1)[:levels]
            return tuple((px(t), sum(e[1] for e in queues[d][t])) for t in ticks)

        return BookSnapshot(side(1), side(-1))

    center = round(start_price / tick_size)
    next_id = 1
    for k in range(levels):
        for d, tick in ((1, center - 1 - k), (-1, center + 1 + k)):
            for _ in range(rng.randint(1, 3)):
                add(next_id, d, tick, 100 * rng.randint(1, 5))
                next_id += 1
    initial = snapshot()

    messages: list[Message] = []
    snapshots: list[BookSnapshot] = []
    t = start_time
    next_id = 10_000_000

    def emit(kind: MessageType, oid: int, size: int, tick: int, d: int) -> None:
        messages.append(Message(round(t, 9), int(kind), oid, size, px(tick), d))
        snapshots.append(snapshot())

    while len(messages) < n_messages:
        t += rng.expovariate(20.0)  # ~20 events per second
        u = rng.random()
        empty = best(1) is None or best(-1) is None
        if u < 0.47 or empty or len(live) < 4:
            d = 1 if (best(1) is None or (best(-1) is not None and rng.random() < 0.5)) else -1
            opp = best(-d)
            own = best(d)
            ref = opp if opp is not None else (own + d if own is not None else center + d)
            tick = ref - d * rng.choice((1, 1, 1, 2, 2, 3, 4, 6, 9))
            if tick <= 0:
                continue
            qty = 100 * rng.randint(1, 5)
            add(next_id, d, tick, qty)
            emit(MessageType.SUBMIT, next_id, qty, tick, d)
            next_id += 1
        elif u < 0.52:
            oid = live[int(rng.random() * len(live))]
            d, tick = where[oid]
            entry = next(e for e in queues[d][tick] if e[0] == oid)
            if entry[1] < 2:
                continue
            cut = rng.randint(1, entry[1] - 1)
            entry[1] -= cut
            emit(MessageType.CANCEL, oid, cut, tick, d)
        elif u < 0.87:
            oid = live[int(rng.random() * len(live))]
            d, tick = where[oid]
            size = next(e[1] for e in queues[d][tick] if e[0] == oid)
            drop(oid)
            emit(MessageType.DELETE, oid, size, tick, d)
        elif u < 0.98:
            d = 1 if rng.random() < 0.5 else -1  # side of the resting orders being hit
            top = best(d)
            assert top is not None
            remaining = rng.randint(1, sum(e[1] for e in queues[d][top]) + 300)
            while remaining > 0 and (level := best(d)) is not None:
                maker = queues[d][level][0]
                q = min(remaining, maker[1])
                remaining -= q
                if q == maker[1]:
                    drop(maker[0])
                else:
                    maker[1] -= q
                emit(MessageType.EXECUTE, maker[0], q, level, d)
        else:
            bid, ask = best(1), best(-1)
            assert bid is not None
            assert ask is not None
            direction = 1 if rng.random() < 0.5 else -1
            emit(MessageType.EXECUTE_HIDDEN, 0, 100 * rng.randint(1, 3), (bid + ask) // 2, direction)
    return LobsterDay(messages[:n_messages], initial, snapshots[:n_messages])
