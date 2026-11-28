"""The Gymnasium market-making environment."""

from __future__ import annotations

import math

import pytest

gym = pytest.importorskip("gymnasium")
np = pytest.importorskip("numpy")

from gymnasium.utils.env_checker import check_env  # noqa: E402

from microbook.rl import MarketMakingEnv  # noqa: E402
from microbook.sim import MarketConfig  # noqa: E402


def rollout(env: MarketMakingEnv, seed: int, policy) -> tuple[list[float], list, dict]:
    obs, info = env.reset(seed=seed)
    rewards, observations = [], [obs]
    done = False
    while not done:
        obs, r, done, truncated, info = env.step(policy(obs))
        assert not truncated
        rewards.append(r)
        observations.append(obs)
    return rewards, observations, info


def test_passes_the_gymnasium_checker() -> None:
    check_env(MarketMakingEnv(horizon=300), skip_render_check=True)


def test_episode_length_spaces_and_render() -> None:
    env = MarketMakingEnv(horizon=500, decision_interval=10, render_mode="ansi")
    rewards, observations, info = rollout(env, 0, lambda _: np.array([0, 0]))
    assert len(rewards) == 50
    assert all(env.observation_space.contains(o) for o in observations)
    assert info["t"] == env.warmup + 500
    assert observations[-1][5] == 0.0  # no time left
    assert env.render().startswith("t=700")


def test_same_seed_same_episode_and_different_seeds_differ() -> None:
    env = MarketMakingEnv(horizon=400)
    rng = np.random.default_rng(0)
    actions = [rng.integers(0, 6, size=2) for _ in range(40)]
    it1, it2 = iter(actions), iter(actions)
    r1, o1, _ = rollout(env, 3, lambda _: next(it1))
    r2, o2, _ = rollout(env, 3, lambda _: next(it2))
    assert r1 == r2
    assert all((a == b).all() for a, b in zip(o1, o2, strict=True))
    r3, _, _ = rollout(env, 4, lambda _: np.array([1, 1]))
    assert r3 != r1


def test_rewards_add_up_to_the_pnl_in_ticks() -> None:
    env = MarketMakingEnv(horizon=2_000)
    rewards, _, info = rollout(env, 1, lambda _: np.array([0, 0]))
    assert info["volume"] > 0
    assert math.isclose(sum(rewards) * 0.01, info["pnl"], rel_tol=1e-9, abs_tol=1e-9)


def test_inventory_penalty_and_limit() -> None:
    env = MarketMakingEnv(horizon=2_000, inv_limit=10, inventory_penalty=0.001)
    env.reset(seed=2)
    inventories = []
    done = False
    while not done:
        pnl_before = env._last_pnl
        _, r, done, _, info = env.step(np.array([0, 5]))  # lean to buy
        inventories.append(info["inventory"])
        expected = (info["pnl"] - pnl_before - 0.001 * info["inventory"] ** 2) / 0.01
        assert math.isclose(r, expected, abs_tol=1e-9)
    # it reaches the limit, and one in-flight quote overshoots it by at most its size
    assert max(inventories) >= 10
    assert max(abs(q) for q in inventories) <= 10 + env.size


def test_invalid_arguments() -> None:
    with pytest.raises(ValueError, match="positive"):
        MarketMakingEnv(horizon=0)
    with pytest.raises(ValueError, match="positive"):
        MarketMakingEnv(size=0)
    with pytest.raises(ValueError, match="render_mode"):
        MarketMakingEnv(render_mode="human")
    with pytest.raises(RuntimeError, match="reset"):
        MarketMakingEnv().step(np.array([0, 0]))


def test_realistic_market_works() -> None:
    env = MarketMakingEnv(MarketConfig.realistic(), horizon=300)
    rewards, _, _ = rollout(env, 0, lambda _: np.array([2, 2]))
    assert len(rewards) == 30
