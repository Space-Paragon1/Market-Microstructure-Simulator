"""Learn a market-making policy in ``MarketMakingEnv`` with the cross-entropy method.

The policy is linear with the usual market-making structure: a half-spread
shared by both sides, and a skew that moves both quotes the same way::

    width = base + w_spread * spread + w_vol * volatility
    skew  = k_sign * sign(inventory) + k_inv * inventory - k_imb * imbalance - k_move * last_move
    bid offset = clip(round(width + skew), 0, max_offset)
    ask offset = clip(round(width - skew), 0, max_offset)

(The sign feature lets it shift by whole ticks as soon as it holds a position.) The
cross-entropy method (CEM) samples weight vectors from a Gaussian, scores each
on the same training seeds, refits the Gaussian to the best fraction and
repeats. It needs nothing beyond numpy, which makes it a compact baseline;
any Gymnasium-compatible library (e.g. Stable-Baselines3) works with the
environment too.

The learned policy is compared with fixed policies on held-out seeds.

Usage
    python examples/rl_market_making.py                      # about a minute
    python examples/rl_market_making.py --iterations 2 --population 8 --train-seeds 2 --test-seeds 4
"""

from __future__ import annotations

import argparse
import statistics
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from microbook.rl import MarketMakingEnv
from microbook.sim import MarketConfig

ENV_KW = {"horizon": 4_000, "decision_interval": 10, "max_offset": 5, "inv_limit": 40, "inventory_penalty": 2e-5}
PARAMS = ["base", "w_spread", "w_vol", "k_sign", "k_inv", "k_imb", "k_move"]
Policy = Callable[[np.ndarray], np.ndarray]


def linear_policy(w: np.ndarray) -> Policy:
    base, w_spread, w_vol, k_sign, k_inv, k_imb, k_move = (float(x) for x in w)
    hi = ENV_KW["max_offset"]

    def act(obs: np.ndarray) -> np.ndarray:
        inv, spread, imb, move, vol = obs[0], obs[1], obs[2], obs[3], obs[4]
        width = base + w_spread * spread + w_vol * vol
        skew = k_sign * np.sign(inv) + k_inv * inv - k_imb * imb - k_move * move
        return np.clip(np.rint([width + skew, width - skew]), 0, hi).astype(np.int64)

    return act


def fixed_policy(bid: int, ask: int) -> Policy:
    a = np.array([bid, ask], dtype=np.int64)
    return lambda _obs: a


def skew_policy(obs: np.ndarray) -> np.ndarray:
    """Hand-written, the library's MarketMaker rule: join the touch and shift both
    quotes 2 ticks against any inventory."""
    s = int(np.sign(obs[0])) * 2
    return np.array([max(0, s), max(0, -s)], dtype=np.int64)


def se(xs: list[float]) -> float:
    return statistics.stdev(xs) / len(xs) ** 0.5 if len(xs) > 1 else float("nan")


def run_episode(policy: Policy, seed: int) -> tuple[float, float, int]:
    """(return, final PnL, max |inventory|) of one episode."""
    env = MarketMakingEnv(MarketConfig(), **ENV_KW)
    obs, _ = env.reset(seed=seed)
    total, done, worst = 0.0, False, 0
    info: dict = {}
    while not done:
        obs, r, done, _, info = env.step(policy(obs))
        total += r
        worst = max(worst, abs(info["inventory"]))
    return total, info["pnl"], worst


def score(job: tuple[str, object, int]) -> tuple[float, float, int]:
    kind, params, seed = job
    if kind == "linear":
        policy = linear_policy(np.asarray(params))
    elif kind == "fixed":
        policy = fixed_policy(*params)  # type: ignore[misc]
    elif kind == "skew":
        policy = skew_policy
    else:
        rng = np.random.default_rng(seed)
        policy = lambda _obs: rng.integers(0, ENV_KW["max_offset"] + 1, size=2)  # noqa: E731
    return run_episode(policy, seed)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iterations", type=int, default=12)
    ap.add_argument("--population", type=int, default=24)
    ap.add_argument("--elite", type=float, default=0.25)
    ap.add_argument("--train-seeds", type=int, default=4)
    ap.add_argument("--test-seeds", type=int, default=32)
    args = ap.parse_args()

    rng = np.random.default_rng(0)
    train = list(range(args.train_seeds))
    test = list(range(1_000, 1_000 + args.test_seeds))
    mean = np.zeros(len(PARAMS))
    mean[0] = 1.0  # start from "1 tick out on both sides, no skew"
    std = np.full(len(PARAMS), 1.5)
    n_elite = max(2, int(args.population * args.elite))

    t0 = time.perf_counter()
    with ProcessPoolExecutor() as pool:
        print(f"CEM: {args.iterations} iterations x {args.population} candidates x {len(train)} seeds\n")
        for it in range(args.iterations):
            cands = mean + std * rng.standard_normal((args.population, mean.size))
            jobs = [("linear", c.tolist(), s) for c in cands for s in train]
            results = list(pool.map(score, jobs))
            fitness = np.array(
                [
                    statistics.fmean(r[0] for r in results[i * len(train) : (i + 1) * len(train)])
                    for i in range(len(cands))
                ]
            )
            elite = cands[np.argsort(fitness)[-n_elite:]]
            mean, std = elite.mean(axis=0), elite.std(axis=0) + 0.05
            print(f"  iteration {it + 1:2d}: best {fitness.max():8.1f}  mean {fitness.mean():8.1f}")

        policies: dict[str, tuple[str, object]] = {
            "random": ("random", None),
            "fixed: join the touch (0, 0)": ("fixed", (0, 0)),
            "fixed: 1 tick out (1, 1)": ("fixed", (1, 1)),
            "fixed: 3 ticks out (3, 3)": ("fixed", (3, 3)),
            "hand-written: MarketMaker rule": ("skew", None),
            "learned (CEM, linear)": ("linear", mean.tolist()),
        }
        print(f"\nHeld-out evaluation on {len(test)} seeds (return = PnL - inventory penalty, in ticks)\n")
        print(f"{'policy':<30} {'return':>16} {'PnL ($)':>16} {'max |inv|':>10}")
        returns: dict[str, list[float]] = {}
        for name, (kind, params) in policies.items():
            res = list(pool.map(score, [(kind, params, s) for s in test]))
            ret = returns[name] = [r[0] for r in res]
            pnl = [r[1] for r in res]
            ret_s = f"{statistics.fmean(ret):8.1f} ± {se(ret):5.1f}"
            pnl_s = f"{statistics.fmean(pnl):8.2f} ± {se(pnl):5.2f}"
            print(f"{name:<30} {ret_s} {pnl_s} {statistics.fmean(r[2] for r in res):10.1f}")
        # same seeds for every policy, so compare them pairwise
        learned, rule = returns["learned (CEM, linear)"], returns["hand-written: MarketMaker rule"]
        diff = [a - b for a, b in zip(learned, rule, strict=True)]
        print(f"\nlearned - MarketMaker rule, paired by seed: {statistics.fmean(diff):.1f} ± {se(diff):.1f} ticks")

    print("\nLearned parameters (ticks)\n")
    for n, v in zip(PARAMS, mean, strict=True):
        print(f"  {n:<9} {v:6.2f}")
    print(f"\n{time.perf_counter() - t0:.0f}s")


if __name__ == "__main__":
    main()
