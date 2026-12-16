"""The starting belief (blend of recent seasons), the league data and the backtest."""

import numpy as np
import pytest

from calbot_model import backtest, league, model, prior
from conftest import MODEL, read

CAL = 663728


def test_league_files_match_reporting(seasons):
    facts = read(MODEL / "data" / "league" / "known_facts.json")["league_hr"]
    for y, hr in facts.items():
        doc = read(MODEL / "data" / "league" / f"{y}.json")
        assert doc["league"]["hr"] == hr, y
        assert not league.check(doc)
    assert seasons[2025]["players"][CAL]["hr"] == 60  # matches his game log


def test_blend_by_hand(seasons):
    s = prior.Settings((2, 1, 0), 600, 200, 1, 0.9)
    b = prior.belief(CAL, 2027, seasons, s)
    # 2026: 23 HR in 530 PA (126 G); 2025: 60 in 705 (159 G); 2024 has weight 0.
    lg = (2 * 530 * seasons[2026]["hr_per_pa"] + 705 * seasons[2025]["hr_per_pa"]) / (2 * 530 + 705)
    assert b.rate == pytest.approx((2 * 23 + 60 + 600 * lg) / (2 * 530 + 705 + 600))
    assert b.share == pytest.approx((2 * 126 + 159) / (3 * 162) * 0.9)
    assert b.pa_per_game == pytest.approx((2 * 530 + 705) / (2 * 126 + 159))
    assert [r["season"] for r in b.detail["seasons"]] == [2026, 2025]


def test_needs_league_data(settings):
    with pytest.raises(ValueError):
        prior.belief(CAL, 2027, {}, settings)


def test_updates_on_plate_appearances(belief2025):
    before = model.posterior(model.GameState(0, 0, 0, 162), belief2025)
    after = model.posterior(model.GameState(40, 15, 40, 162, 170), belief2025)
    assert after[0] == before[0] + 15 and after[1] == before[1] + 170
    assert after[0] / after[1] > before[0] / before[1]  # a hot start raises the rate


def test_odds_carry_the_belief(log2025, bet2025, records, belief2025, validate):
    from calbot_model import run

    r = run.compute(log2025, bet2025, records, belief2025, through_game=5, simulations=300, run_id="2026-12-02T00-00-00Z")
    validate("odds", r["odds"])
    m = r["odds"]["model"]
    assert [x["season"] for x in m["seasons"]] == [2024, 2023]
    assert m["rate_per_pa"] == pytest.approx(belief2025.rate, abs=1e-6)


def test_backtest_picks_players_before_the_season(seasons):
    ts = backtest.targets(seasons, [2024])
    assert len(ts) == backtest.TOP_N
    prev = seasons[2023]["players"]
    cutoff = min(prev[t["id"]]["hr"] for t in ts)
    assert all(p["hr"] <= cutoff for pid, p in prev.items() if pid not in {t["id"] for t in ts})


def test_backtest_output(seasons, settings, validate, monkeypatch):
    monkeypatch.setattr(backtest, "TRAIN", [2019])
    monkeypatch.setattr(backtest, "TEST", [2024])
    doc = backtest.run(seasons, settings, sims=300)
    validate("backtest", doc)
    assert sum(doc["test"]["pit"]) == pytest.approx(1, abs=0.01)


def test_scores():
    f = np.array([10] * 50 + [20] * 50)
    s = backtest.score(f, 20)
    assert s["log"] == pytest.approx(np.log(0.5)) and s["c90"] and s["pit"] == pytest.approx(0.75)
    assert backtest.score(f, 40)["log"] == pytest.approx(np.log(0.5 / 100))
