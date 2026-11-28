"""Replay a day of order-by-order data and backtest market makers against it.

Steps
  1. rebuild the book from the messages and compare it with the recorded
     snapshots (a direct check of the engine's price-time priority);
  2. backtest a market maker at several latencies against the historical flow;
  3. measure the day's stylized facts.

Data are LOBSTER files (lobsterdata.com; academic sample days are available
on request). Without arguments the script uses a synthetic LOBSTER-format day
from ``microbook.replay.synthetic_day``.

Usage
    python examples/replay_lobster.py                                   # synthetic day
    python examples/replay_lobster.py AAPL_..._message_10.csv AAPL_..._orderbook_10.csv
    python examples/replay_lobster.py MSG.csv BOOK.csv --max-messages 200000
"""

from __future__ import annotations

import argparse
import time
from collections import Counter

from microbook.replay import LobsterDay, build_replay, check_reconstruction, load_lobster, synthetic_day
from microbook.sim import AdaptiveMarketMaker, AdaptiveMMConfig, format_table, strategy_report
from microbook.stylized import stylized_facts

TIME_UNIT = 1e-3  # 1 clock unit = 1 ms
LATENCIES_MS = (0, 1, 10, 100)
MARKOUTS_MS = (100, 1_000, 10_000)


def backtest(day: LobsterDay, latency: int, tick: float) -> tuple[dict[str, float], Counter[str]]:
    cfg = AdaptiveMMConfig(
        size=50, tick_interval=100, latency=latency, inv_limit=500, inv_k=0.004, max_skew_ticks=4, vol_window=50
    )
    mm = AdaptiveMarketMaker(cfg, name="mm")
    replay = build_replay(day, [mm], tick_size=tick, time_unit=TIME_UNIT, snapshot_every=100)
    sim = replay.run()
    row = strategy_report(sim, ["mm"], horizons=MARKOUTS_MS)["mm"]
    return row, replay.flow.stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("message_file", nargs="?")
    ap.add_argument("orderbook_file", nargs="?")
    ap.add_argument("--max-messages", type=int, default=None)
    ap.add_argument("--tick", type=float, default=0.01)
    ap.add_argument("--synthetic-messages", type=int, default=100_000)
    args = ap.parse_args()

    if args.message_file and args.orderbook_file:
        day = load_lobster(args.message_file, args.orderbook_file, max_messages=args.max_messages)
        source = args.message_file
    else:
        day = synthetic_day(args.synthetic_messages, levels=10, seed=1)
        source = "synthetic_day(levels=10, seed=1)"

    msgs = day.messages
    hours = (msgs[-1].time - msgs[0].time) / 3600
    mix = Counter(m.kind for m in msgs)
    print(f"\n{source}: {len(msgs):,} messages over {hours:.2f} h, {day.levels} levels")
    print("message mix: " + ", ".join(f"type {k}: {v / len(msgs):.1%}" for k, v in sorted(mix.items())))

    t0 = time.perf_counter()
    r = check_reconstruction(day, tick_size=args.tick)
    print(
        f"\n1. Reconstruction ({time.perf_counter() - t0:.1f}s): top of book matches after "
        f"{r.top_of_book_match:.2%} of messages, all {r.levels} levels after {r.depth_match:.2%} "
        f"(first mismatch: {r.first_mismatch}; rejected ops: {r.rejected}; "
        f"unfilled execution qty: {r.unfilled_execution_qty})"
    )

    t0 = time.perf_counter()
    rows: dict[str, dict[str, float]] = {}
    for lat in LATENCIES_MS:
        row, stats = backtest(day, lat, args.tick)
        row["divergence_qty"] = stats["unfilled_execution_qty"]
        rows[f"latency {lat} ms"] = row
    cols = ["final", "sharpe", "volume", "spread_capture", *(f"markout_{h}" for h in MARKOUTS_MS), "divergence_qty"]
    print(f"\n2. Adaptive market maker, 50-share quotes ({time.perf_counter() - t0:.1f}s; markouts in ms, $/share)\n")
    print(format_table(rows, cols, precision=4))

    replay = build_replay(day, tick_size=args.tick, time_unit=TIME_UNIT)
    sim = replay.run()
    f = stylized_facts(
        sim.result.mid_path,
        sim.result.fills,
        end=replay.flow.horizon,
        dt_short=1_000,
        dt_long=60_000,
        vol_lags=(1, 10, 60),
        sign_lags=(1, 10, 100),
    )
    print(f"\n3. Stylized facts ({f.n_returns:,} one-second returns, {f.n_trades:,} trades)\n")
    for k, v in f.rows().items():
        print(f"  {k:<26} {v: .3f}")


if __name__ == "__main__":
    main()
