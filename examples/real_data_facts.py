"""The stylized facts of a real market, measured with the same code as the simulator's.

Downloads every public BTC/USD trade on Kraken in a fixed window (by default the
whole UTC day of 2024-06-04, about 30,000 trades), so anyone running this gets
the same data. It then computes the statistics of ``examples/stylized_facts.py``
on that day and on the realistic simulator preset, side by side.

Kraken's public trades endpoint needs no account or key. The download is cached
as a CSV next to this script (``.data/``), so later runs work offline.

How real trades become the inputs of ``microbook.stylized``

* **Price path.** Real trades carry no midprice, so the price at a time is the
  price of the last trade (in the simulator it is the mid). Trade prices bounce
  between the bid and the ask, which adds a little negative autocorrelation to
  the shortest returns.
* **Clock.** One simulator step is read as one second, so a 10-step return is a
  10-second return on both sides.
* **Order signs.** Kraken labels each trade with the side of the aggressor. A
  market order that walks through several resting orders prints several trades
  with the same timestamp and side; those count as one, as in the simulator.

Usage
    python examples/real_data_facts.py                       # download (or reuse) and compare
    python examples/real_data_facts.py --sim-seeds 2         # quicker simulator column
    python examples/real_data_facts.py --start 2024-06-05T00:00:00 --hours 6
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from microbook.stylized import (
    acf,
    aggressor_signs,
    excess_kurtosis,
    hill_tail_index,
    log_lags,
    power_law_fit,
    sample_returns,
)

API = "https://api.kraken.com/0/public/Trades"
PAIR = "XBTUSD"
DEFAULT_START = "2024-06-04T00:00:00"
DEFAULT_HOURS = 24.0
CACHE = Path(__file__).resolve().parent / ".data"

KURT_DTS = (10, 100, 1_000)
ACF_DT = 10
VOL_LAGS = (1, 10, 100)  # in units of ACF_DT: 10 s, 100 s, 1,000 s
SIGN_LAGS = tuple(log_lags(1_000, 14))
SIGN_SHOW = (1, 10, 100, 1_000)


# --------------------------------------------------------------------------- #
# Kraken data                                                                 #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Trade:
    """One public trade."""

    time: float  # Unix time, seconds
    price: float
    volume: float  # in BTC
    side: int  # +1 if the aggressor bought, -1 if it sold


def parse_trades(payload: dict[str, Any]) -> tuple[list[Trade], str]:
    """Trades and the pagination cursor from one response of Kraken's ``Trades`` endpoint.

    A response looks like ``{"error": [], "result": {"XXBTZUSD": [[price, volume, time,
    "b"|"s", "m"|"l", misc, trade_id], ...], "last": "<cursor>"}}``.
    """
    if payload.get("error"):
        raise RuntimeError(f"Kraken API error: {payload['error']}")
    result = payload["result"]
    last = str(result["last"])
    rows = next(v for k, v in result.items() if k != "last")
    trades = []
    for row in rows:
        side = row[3]
        if side not in ("b", "s"):
            raise ValueError(f"unknown trade side {side!r}")
        trades.append(Trade(float(row[2]), float(row[0]), float(row[1]), 1 if side == "b" else -1))
    return trades, last


def fetch_page(since: str, *, retries: int = 6) -> dict[str, Any]:
    """One page of trades after ``since``, retrying rate limits and network errors with backoff."""
    url = f"{API}?pair={PAIR}&since={since}"
    request = urllib.request.Request(url, headers={"User-Agent": "microbook-example"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload: dict[str, Any] = json.load(response)
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == retries - 1:
                raise
            print(f"  network error ({exc}); retrying")
        else:
            if not any("Too many requests" in e for e in payload.get("error", [])):
                return payload
            print("  rate limited; waiting")
        time.sleep(2 * 2**attempt)
    raise RuntimeError("Kraken kept refusing the request")


def download(start: float, end: float) -> list[Trade]:
    """Every trade with ``start <= time < end``, page by page (1,000 trades per page)."""
    out: list[Trade] = []
    since = str(int(start * 1e9))  # the cursor is in nanoseconds
    while True:
        trades, since = parse_trades(fetch_page(since))
        out.extend(t for t in trades if start <= t.time < end)
        if not trades or trades[-1].time >= end:
            return out
        print(f"  {len(out):,} trades, up to {datetime.fromtimestamp(trades[-1].time, timezone.utc):%H:%M:%S} UTC")
        time.sleep(1.1)  # stay under the public rate limit


def write_csv(trades: Iterable[Trade], path: Path) -> None:
    """Save trades as CSV (time, price, volume, side)."""
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "price", "volume", "side"])
        for t in trades:
            w.writerow([repr(t.time), repr(t.price), repr(t.volume), t.side])


def read_csv(path: Path) -> list[Trade]:
    """Trades saved by ``write_csv``."""
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    return [Trade(float(r["time"]), float(r["price"]), float(r["volume"]), int(r["side"])) for r in rows]


def load_trades(start: float, end: float) -> list[Trade]:
    """The window's trades, from the cache if it has them, otherwise from Kraken."""
    CACHE.mkdir(exist_ok=True)
    path = CACHE / f"kraken_{PAIR}_{int(start)}_{int(end)}.csv"
    if path.exists():
        return read_csv(path)
    print(f"Downloading {PAIR} trades from Kraken ...")
    trades = download(start, end)
    if not trades:
        raise RuntimeError("no trades in the window")
    write_csv(trades, path)
    return trades


# --------------------------------------------------------------------------- #
# Inputs of the stylized-facts toolkit                                        #
# --------------------------------------------------------------------------- #


def price_path(trades: Sequence[Trade], start: float) -> list[tuple[int, float]]:
    """``(second, last trade price)``: a step function on a one-second clock from ``start``."""
    return [(int(t.time - start), t.price) for t in trades]


def trade_signs(trades: Sequence[Trade]) -> list[int]:
    """One sign per aggressive order: consecutive trades with the same time and side are one sweep."""
    out: list[int] = []
    prev: tuple[float, int] | None = None
    for t in trades:
        key = (t.time, t.side)
        if key != prev:
            out.append(t.side)
        prev = key
    return out


def facts(path: Sequence[tuple[int, float]], signs: Sequence[int], end: int) -> dict[str, Any]:
    """The statistics of ``examples/stylized_facts.py`` for one price path and sign series."""
    r10 = sample_returns(path, ACF_DT, end=end)
    r100 = sample_returns(path, 100, end=end)
    vlags = [k for k in VOL_LAGS if k < len(r10) - 1]
    slags = [k for k in SIGN_LAGS if k < len(signs) - 1]
    sign_acf = dict(zip(slags, acf(signs, slags), strict=True)) if slags else {}
    return {
        "hill": hill_tail_index(r10),
        "kurtosis": {dt: excess_kurtosis(sample_returns(path, dt, end=end)) for dt in KURT_DTS},
        "acf_r100_1": acf(r100, [1])[0] if len(r100) > 2 else math.nan,
        "acf_r10_1": acf(r10, [1])[0] if len(r10) > 2 else math.nan,
        "acf_abs": dict(zip(vlags, acf([abs(x) for x in r10], vlags), strict=True)) if vlags else {},
        "sign_acf": sign_acf,
        "sign_gamma": power_law_fit(list(sign_acf), list(sign_acf.values()))[0] if sign_acf else math.nan,
        "n_returns": len(r10),
        "n_trades": len(signs),
    }


def simulated(job: tuple[int, int]) -> dict[str, Any]:
    """Facts of one run of the realistic preset, a step read as one second."""
    from microbook.sim import MarketConfig, build_market

    seed, horizon = job
    sim = build_market(MarketConfig.realistic(seed=seed, snapshot_every=1_000), horizon=horizon).run(horizon)
    return facts(sim.result.mid_path, aggressor_signs(sim.result.fills), horizon)


# --------------------------------------------------------------------------- #
# Report                                                                      #
# --------------------------------------------------------------------------- #


def mean(rows: Sequence[dict[str, Any]], *keys: Any) -> float:
    vals = []
    for r in rows:
        v: Any = r
        for k in keys:
            v = v.get(k, math.nan) if isinstance(v, dict) else math.nan
        vals.append(v)
    vals = [v for v in vals if not math.isnan(v)]
    return statistics.fmean(vals) if vals else math.nan


def nearest(curve: dict[int, float], lag: int) -> int | None:
    return min(curve, key=lambda k: abs(k - lag)) if curve else None


def table(real: dict[str, Any], sim_rows: Sequence[dict[str, Any]]) -> str:
    def f(x: float, prec: int = 2) -> str:
        return "-" if math.isnan(x) else f"{x:.{prec}f}"

    def both(*keys: Any, prec: int = 2) -> tuple[str, str]:
        r: Any = real
        for k in keys:
            r = r.get(k, math.nan) if isinstance(r, dict) else math.nan
        return f(mean(sim_rows, *keys), prec), f(r, prec)

    def joined(pairs: list[tuple[str, str]]) -> tuple[str, str]:
        return " / ".join(p[0] for p in pairs), " / ".join(p[1] for p in pairs)

    sign_lag = {lag: nearest(real["sign_acf"], lag) for lag in SIGN_SHOW}
    rows = [
        ("Tail index (Hill, 10 s returns)", *both("hill")),
        ("Excess kurtosis at 10 s / 100 s / 1,000 s", *joined([both("kurtosis", dt, prec=1) for dt in KURT_DTS])),
        ("Return autocorrelation, lag 1 (100 s returns)", *both("acf_r100_1")),
        ("Return autocorrelation, lag 1 (10 s returns)", *both("acf_r10_1")),
        (
            "|Return| autocorrelation at 10 s / 100 s / 1,000 s",
            *joined([both("acf_abs", k) for k in VOL_LAGS]),
        ),
        (
            "Order-sign autocorrelation, lag 1 / 10 / 100 / 1,000",
            *joined([both("sign_acf", sign_lag[k]) for k in SIGN_SHOW]),
        ),
        ("Order-sign decay, fitted exponent", *both("sign_gamma")),
    ]
    header = ("Statistic", "Simulator (.realistic())", "Kraken BTC/USD")
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(3)]
    lines = [
        "  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths, strict=True)))
        for r in [header, *rows]
    ]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default=DEFAULT_START, help="window start, UTC (ISO 8601)")
    ap.add_argument("--hours", type=float, default=DEFAULT_HOURS, help="window length")
    ap.add_argument("--sim-seeds", type=int, default=8, help="simulator runs to average")
    ap.add_argument("--sim-horizon", type=int, default=200_000, help="steps per simulator run")
    args = ap.parse_args()

    start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc).timestamp()
    end = start + args.hours * 3600
    trades = load_trades(start, end)
    real = facts(price_path(trades, start), trade_signs(trades), int(end - start))
    volume = sum(t.volume for t in trades)
    print(
        f"\nKraken {PAIR}, {args.start} UTC + {args.hours:g} h: {len(trades):,} trades "
        f"({real['n_trades']:,} aggressive orders), {volume:,.1f} BTC, "
        f"price {min(t.price for t in trades):,.0f}-{max(t.price for t in trades):,.0f}"
    )

    t0 = time.perf_counter()
    with ProcessPoolExecutor() as pool:
        sim_rows = list(pool.map(simulated, [(s, args.sim_horizon) for s in range(1, args.sim_seeds + 1)]))
    print(
        f"Simulator: MarketConfig.realistic(), {args.sim_seeds} seeds x {args.sim_horizon:,} steps "
        f"({time.perf_counter() - t0:.0f} s)\n"
    )
    print(table(real, sim_rows))


if __name__ == "__main__":
    main()
