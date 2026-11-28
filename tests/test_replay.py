"""Historical replay: LOBSTER I/O, exact reconstruction and strategy backtests."""

from __future__ import annotations

import math

import pytest

from microbook import LimitOrderBook, Order, Side
from microbook.replay import (
    BookSnapshot,
    HistoricalFlow,
    LobsterDay,
    Message,
    MessageType,
    build_replay,
    check_reconstruction,
    load_lobster,
    read_lobster_orderbook,
    synthetic_day,
    write_lobster,
)
from microbook.sim import Action, MarketMaker, Strategy

T0 = 34_200.0


def book(bids: list[tuple[float, int]], asks: list[tuple[float, int]]) -> BookSnapshot:
    return BookSnapshot(tuple(bids), tuple(asks))


def msg(dt: float, kind: MessageType, oid: int, size: int, price: float, direction: int) -> Message:
    return Message(T0 + dt, int(kind), oid, size, price, direction)


class Quoter(Strategy):
    """Places fixed orders at the start and never changes them."""

    def __init__(self, name: str, orders: list[tuple[Side, float, int]]) -> None:
        super().__init__(name)
        self.orders = orders

    def on_start(self, now: int, lob: LimitOrderBook) -> list[Action]:
        return [
            Action.submit(Order.limit(self.next_order_id(), side, px, qty, post_only=True), now)
            for side, px, qty in self.orders
        ]


# --------------------------------------------------------------------------- #
# Reconstruction                                                              #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("seed", "levels"), [(0, 5), (1, 1), (2, 10)])
def test_reconstruction_of_reference_model_is_exact(seed: int, levels: int) -> None:
    day = synthetic_day(5_000, levels=levels, seed=seed)
    kinds = {m.kind for m in day.messages}
    assert kinds == {1, 2, 3, 4, 5}  # every message type is exercised
    r = check_reconstruction(day)
    assert r.messages == 5_000
    assert r.levels == levels
    assert r.top_of_book_match == 1.0
    assert r.depth_match == 1.0
    assert r.first_mismatch is None
    assert r.rejected == 0
    assert r.unfilled_execution_qty == 0


def test_reconstruction_detects_a_wrong_snapshot() -> None:
    day = synthetic_day(500, seed=4)
    snaps = list(day.snapshots)
    b = snaps[100]
    snaps[100] = BookSnapshot(((b.bids[0][0], b.bids[0][1] + 1), *b.bids[1:]), b.asks)
    r = check_reconstruction(LobsterDay(day.messages, day.initial_book, snaps))
    assert r.first_mismatch == 100
    assert r.depth_match == pytest.approx(499 / 500)
    assert r.top_of_book_match == pytest.approx(499 / 500)


def test_messages_about_orders_resting_at_the_open_hit_the_seeded_level() -> None:
    day = LobsterDay(
        [
            msg(0.1, MessageType.CANCEL, 7, 30, 99.99, 1),  # partial cancel of an unknown order
            msg(0.2, MessageType.EXECUTE, 8, 20, 99.99, 1),  # execution of an unknown order
            msg(0.3, MessageType.DELETE, 9, 50, 100.01, -1),  # deletion of an unknown order
        ],
        book([(99.99, 100)], [(100.01, 80)]),
        [
            book([(99.99, 70)], [(100.01, 80)]),
            book([(99.99, 50)], [(100.01, 80)]),
            book([(99.99, 50)], [(100.01, 30)]),
        ],
    )
    r = check_reconstruction(day)
    assert r.depth_match == 1.0
    assert r.rejected == 0


def test_hidden_cross_halt_and_unknown_messages_leave_the_book_alone() -> None:
    flow = HistoricalFlow([msg(0, MessageType.SUBMIT, 1, 10, 100.0, 1)])
    assert flow.translate(msg(0, MessageType.EXECUTE_HIDDEN, 0, 5, 100.0, 1), 0) == []
    assert flow.translate(msg(0, MessageType.CROSS, 0, 5, 100.0, 1), 0) == []
    assert flow.translate(msg(0, MessageType.HALT, 0, 0, -0.0001, -1), 0) == []
    assert flow.translate(Message(T0, 9, 0, 0, 0.0, 0), 0) == []
    assert flow.stats == {"execute_hidden": 1, "cross": 1, "halt": 1, "unknown": 1}


# --------------------------------------------------------------------------- #
# Files                                                                       #
# --------------------------------------------------------------------------- #


def test_lobster_files_round_trip(tmp_path) -> None:
    day = synthetic_day(2_000, levels=5, seed=5)
    mfile, bfile = tmp_path / "x_message_10.csv", tmp_path / "x_orderbook_10.csv"
    write_lobster(day, mfile, bfile, levels=10)  # padded with LOBSTER's dummy levels
    assert len(mfile.read_text().splitlines()[0].split(",")) == 6
    assert len(bfile.read_text().splitlines()[0].split(",")) == 40

    loaded = load_lobster(mfile, bfile)
    # the first message seeds the book, as with real files
    assert loaded.initial_book == day.snapshots[0]
    assert loaded.messages == day.messages[1:]
    assert loaded.snapshots == day.snapshots[1:]
    assert check_reconstruction(loaded).depth_match == 1.0

    short = load_lobster(mfile, bfile, max_messages=100)
    assert len(short.messages) == len(short.snapshots) == 100


def test_lobster_reader_rejects_malformed_input(tmp_path) -> None:
    bad = tmp_path / "book.csv"
    bad.write_text("1,2,3\n")
    with pytest.raises(ValueError, match="multiple of 4"):
        read_lobster_orderbook(bad)

    mfile, bfile = tmp_path / "m.csv", tmp_path / "b.csv"
    mfile.write_text("34200.0,1,1,100,1000000,1\n34200.1,1,2,100,1000100,-1\n")
    bfile.write_text("1000100,100,1000000,100\n")
    with pytest.raises(ValueError, match="2 messages but 1"):
        load_lobster(mfile, bfile)
    mfile.write_text("")
    bfile.write_text("")
    with pytest.raises(ValueError, match="empty"):
        load_lobster(mfile, bfile)


# --------------------------------------------------------------------------- #
# Replay in the simulator                                                     #
# --------------------------------------------------------------------------- #


def test_clock_mapping_and_ordering() -> None:
    msgs = [msg(0.0, MessageType.SUBMIT, 1, 10, 100.0, 1), msg(0.0254, MessageType.SUBMIT, 2, 10, 100.01, -1)]
    flow = HistoricalFlow(msgs, time_unit=1e-3)
    assert flow.to_sim_time(T0) == 1
    assert flow.horizon == 26
    with pytest.raises(ValueError, match="time order"):
        HistoricalFlow(msgs[::-1])
    with pytest.raises(ValueError, match="time_unit"):
        HistoricalFlow(msgs, time_unit=0)


def test_replay_without_strategies_ends_on_the_recorded_book() -> None:
    day = synthetic_day(3_000, seed=6)
    replay = build_replay(day)
    sim = replay.run()
    depth = sim.lob.depth(day.levels)
    assert depth["bids"] == list(day.snapshots[-1].bids)
    assert depth["asks"] == list(day.snapshots[-1].asks)
    assert replay.flow.stats["rejected"] == 0
    assert sum(1 for m in day.messages if m.kind == MessageType.EXECUTE) == len(sim.result.fills)


def test_execution_fills_a_strategy_that_is_ahead_and_keeps_the_historical_book() -> None:
    # A strategy bids 100.00, above the historical best bid of 99.99. A seller
    # who historically hit 99.99 for 50 shares hits the strategy first.
    day = LobsterDay(
        [msg(0.01, MessageType.EXECUTE, 77, 50, 99.99, 1)],
        book([(99.99, 100)], [(100.01, 100)]),
        [book([(99.99, 50)], [(100.01, 100)])],
    )
    mm = Quoter("mm", [(Side.BUY, 100.00, 30)])
    replay = build_replay(day, [mm])
    sim = replay.run()
    assert mm.portfolio.position == 30
    fill = next(f for f in sim.result.fills if f.maker_order_id.startswith("mm:"))
    assert (fill.price, fill.qty) == (100.00, 30)
    # 20 shares still hit the historical order; the 30 the strategy took are removed from it
    assert sim.lob.depth(5)["bids"] == [(99.99, 50)]
    assert replay.flow.stats["unfilled_execution_qty"] == 0


def test_execution_respects_the_strategys_place_in_the_queue() -> None:
    # The strategy joins 99.99 behind 100 seeded shares: a 60-share execution
    # does not reach it, a further 60 does (20 for the seed, 40 for it).
    day = LobsterDay(
        [msg(0.01, MessageType.EXECUTE, 1, 60, 99.99, 1), msg(0.02, MessageType.EXECUTE, 1, 40, 99.99, 1)],
        book([(99.99, 100)], [(100.01, 100)]),
        [book([(99.99, 40)], [(100.01, 100)]), book([], [(100.01, 100)])],
    )
    mm = Quoter("mm", [(Side.BUY, 99.99, 50)])
    replay = build_replay(day, [mm])
    replay.run(5)
    assert mm.portfolio.position == 0
    replay.run(20)
    assert mm.portfolio.position == 0  # history exhausts the queue ahead exactly
    assert replay.sim.lob.depth(5)["bids"] == [(99.99, 50)]  # only the strategy's order is left


def test_historical_order_crossing_a_strategy_quote_is_restored() -> None:
    # The strategy bids 100.00 for 30; a historical seller then posts 100 shares
    # at 100.00 (in history it rested). The strategy buys 30, and the seller's
    # order is restored to its historical 100 shares.
    day = LobsterDay(
        [msg(0.01, MessageType.SUBMIT, 5, 100, 100.00, -1), msg(0.02, MessageType.DELETE, 5, 100, 100.00, -1)],
        book([(99.99, 100)], [(100.02, 100)]),
        [book([(99.99, 100)], [(100.00, 100), (100.02, 100)]), book([(99.99, 100)], [(100.02, 100)])],
    )
    mm = Quoter("mm", [(Side.BUY, 100.00, 30)])
    replay = build_replay(day, [mm])
    replay.run(5)
    assert mm.portfolio.position == 30
    assert replay.sim.lob.depth(5)["asks"] == [(100.00, 100), (100.02, 100)]
    replay.run()
    assert replay.sim.lob.depth(5)["asks"] == [(100.02, 100)]
    assert replay.flow.stats["crossed_strategy_qty"] == 30
    assert replay.flow.stats["rejected"] == 0


@pytest.mark.parametrize(("seed", "latency", "size"), [(7, 5, 5), (8, 0, 50), (9, 20, 20)])
def test_market_maker_backtest_is_zero_sum_and_preserves_history(seed: int, latency: int, size: int) -> None:
    day = synthetic_day(15_000, seed=seed)
    mm = MarketMaker("mm", half_spread_ticks=1, size=size, tick_interval=1, latency=latency)
    replay = build_replay(day, [mm], snapshot_every=20)
    sim = replay.run()
    assert sim.exec_metrics["mm"].filled_qty > 0

    mid = sim.lob.midprice()
    assert mid is not None
    total = sum(s.portfolio.total_pnl(mid) for s in sim.strategies)
    assert math.isclose(total, 0.0, abs_tol=1e-6)
    assert sum(s.portfolio.position for s in sim.strategies) == 0
    assert replay.flow.stats["rejected"] == 0
    assert replay.flow.stats["unfilled_execution_qty"] == 0

    # Remove the strategy's orders (some may still be in flight): what is left
    # is exactly the recorded book.
    for oid in [o for o in sim.lob._orders if o.startswith("mm:")]:
        sim.lob.cancel(oid)
    depth = sim.lob.depth(day.levels)
    assert depth["bids"] == list(day.snapshots[-1].bids)
    assert depth["asks"] == list(day.snapshots[-1].asks)


def test_quotes_that_absorb_whole_historical_orders_are_flagged() -> None:
    # Quotes as large as the historical orders swallow some of them whole; the
    # rest of the day is then counterfactual, and the stats say so.
    day = synthetic_day(5_000, seed=1)
    replay = build_replay(day, [MarketMaker("mm", half_spread_ticks=0, size=1_000, tick_interval=1)])
    replay.run()
    assert replay.flow.stats["crossed_strategy_qty"] > 0
    assert replay.flow.stats["unfilled_execution_qty"] > 0
