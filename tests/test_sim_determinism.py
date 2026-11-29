import hashlib

import pytest

from microbook import Order, Side
from microbook.sim import MarketConfig, build_market
from microbook.sim.events import EventType
from microbook.sim.orderflow import FlowConfig, PoissonOrderFlow
from microbook.sim.simulator import MarketSimulator


def test_sim_is_deterministic_given_seed():
    def run(seed: int):
        sim = MarketSimulator()
        sim.schedule(0, EventType.SUBMIT, order=Order("seed_s", Side.SELL, 101.0, 20, ts=0))
        sim.schedule(0, EventType.SUBMIT, order=Order("seed_b", Side.BUY, 99.0, 20, ts=0))

        flow = PoissonOrderFlow(FlowConfig(seed=seed, intensity_per_100=30.0, p_market=0.10))
        for t, o in flow.iter_orders(start=1, end=200, ref_mid=100.0):
            sim.schedule(t, EventType.SUBMIT, order=o)

        res = sim.run(until=200)
        # hashable signature: (maker, taker, price, qty)
        sig = [(f.maker_order_id, f.taker_order_id, f.price, f.qty) for f in res.fills]
        top = sim.lob.top_of_book()
        return sig, top

    sig1, top1 = run(seed=123)
    sig2, top2 = run(seed=123)
    assert sig1 == sig2
    assert top1 == top2


# Golden digests of seeded runs. These back the reproducibility promise in the
# stability policy (README.md): the same version and seed give identical fills on
# every supported Python, pure or compiled. A change here is a change in
# simulated output and must be called out in CHANGELOG.md.
GOLDEN = {
    "simple": (2432, "3f8c9d3623c81833d2bc3469f0e5fda6c090cb38ce42602cc37cbe591333a821"),
    "realistic": (2677, "e163625fc56923553e6510c5d63e2195986b2a98c76fbfd3a3dddd77a4f9c738"),
}


@pytest.mark.parametrize("preset", sorted(GOLDEN))
def test_seeded_runs_match_golden_digest(preset: str):
    cfg = MarketConfig(seed=7) if preset == "simple" else MarketConfig.realistic(seed=7)
    res = build_market(cfg, horizon=3000).run(3000).result
    h = hashlib.sha256()
    for f in res.fills:
        side = f.aggressor_side.value if f.aggressor_side else ""
        h.update(f"{f.ts},{f.taker_order_id},{f.maker_order_id},{f.price!r},{f.qty},{side}\n".encode())
    assert (len(res.fills), h.hexdigest()) == GOLDEN[preset]
