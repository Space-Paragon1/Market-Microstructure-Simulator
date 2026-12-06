"""``examples/real_data_facts.py``: parsing, paging and the inputs it builds, without the network."""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "examples" / "real_data_facts.py"
FIXTURE = Path(__file__).resolve().parent / "data" / "kraken_trades.json"

# The native CI job runs a copy of tests/ outside the checkout.
pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="examples/ is not next to tests/")


@pytest.fixture(scope="module")
def rdf() -> ModuleType:
    spec = importlib.util.spec_from_file_location("real_data_facts", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up while it executes
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def payload() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text())


def test_parse_trades(rdf: ModuleType, payload: dict[str, Any]) -> None:
    trades, last = rdf.parse_trades(payload)
    assert last == "1717459212000000000"
    assert len(trades) == 6
    first = trades[0]
    assert (first.time, first.price, first.volume, first.side) == (1717459200.1234, 70512.1, 0.015, 1)
    assert [t.side for t in trades] == [1, 1, 1, -1, -1, 1]


def test_parse_rejects_errors_and_unknown_sides(rdf: ModuleType, payload: dict[str, Any]) -> None:
    with pytest.raises(RuntimeError, match="EQuery:Unknown asset pair"):
        rdf.parse_trades({"error": ["EQuery:Unknown asset pair"]})
    payload["result"]["XXBTZUSD"][0][3] = "x"
    with pytest.raises(ValueError, match="unknown trade side"):
        rdf.parse_trades(payload)


def test_a_sweep_counts_as_one_aggressive_order(rdf: ModuleType, payload: dict[str, Any]) -> None:
    trades, _ = rdf.parse_trades(payload)
    # the first three trades share a timestamp and a side: one market order walking the book
    assert rdf.trade_signs(trades) == [1, -1, -1, 1]


def test_price_path_is_last_trade_price_per_second(rdf: ModuleType, payload: dict[str, Any]) -> None:
    trades, _ = rdf.parse_trades(payload)
    path = rdf.price_path(trades, start=1717459200.0)
    assert path[0] == (0, 70512.1)
    assert path[-1] == (12, 70511.0)
    returns = rdf.sample_returns(path, 10, end=12)  # one 10-second return: last price at 0 s -> at 10 s
    assert returns == pytest.approx([math.log(70509.9 / 70513.0)])


def test_download_follows_the_cursor_and_keeps_the_window(
    rdf: ModuleType, payload: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = payload["result"]["XXBTZUSD"]
    pages = {
        str(int(1717459201.0 * 1e9)): {"error": [], "result": {"XXBTZUSD": rows[:4], "last": "c1"}},
        "c1": {"error": [], "result": {"XXBTZUSD": rows[4:], "last": "c2"}},
    }
    requested: list[str] = []

    def fake_fetch(since: str) -> dict[str, Any]:
        requested.append(since)
        return pages[since]

    monkeypatch.setattr(rdf, "fetch_page", fake_fetch)
    monkeypatch.setattr(rdf.time, "sleep", lambda s: None)
    trades = rdf.download(1717459201.0, 1717459210.0)
    assert requested == [str(int(1717459201.0 * 1e9)), "c1"]
    assert [t.time for t in trades] == [1717459203.5, 1717459207.25]  # outside the window dropped


def test_fetch_page_retries_rate_limits(rdf: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = [{"error": ["EAPI:Too many requests"]}, {"error": [], "result": {"last": "0"}}]

    class Response:
        def __init__(self, body: dict[str, Any]) -> None:
            self.body = json.dumps(body).encode()

        def read(self, *args: Any) -> bytes:
            return self.body

        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            pass

    monkeypatch.setattr(rdf.urllib.request, "urlopen", lambda *a, **k: Response(answers.pop(0)))
    monkeypatch.setattr(rdf.time, "sleep", lambda s: None)
    assert rdf.fetch_page("0") == {"error": [], "result": {"last": "0"}}
    assert not answers


def test_csv_round_trip(rdf: ModuleType, payload: dict[str, Any], tmp_path: Path) -> None:
    trades, _ = rdf.parse_trades(payload)
    rdf.write_csv(trades, tmp_path / "t.csv")
    assert rdf.read_csv(tmp_path / "t.csv") == trades


def test_facts_on_a_known_series(rdf: ModuleType) -> None:
    # alternating prices: every 10 s return flips sign, so its lag-1 autocorrelation is about -1
    path = [(t, 100.0 + (t // 10) % 2) for t in range(0, 20_000, 10)]
    signs = [1, 1, -1, -1] * 500
    out = rdf.facts(path, signs, end=19_990)
    assert out["acf_r10_1"] == pytest.approx(-1.0, abs=1e-2)
    assert out["n_trades"] == 2_000
    assert out["sign_acf"][1] == pytest.approx(0.0, abs=1e-2)
    assert out["sign_acf"][2] == pytest.approx(-1.0, abs=1e-2)
