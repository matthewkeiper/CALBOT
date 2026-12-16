"""Season of the day: seeded from the date, a draw from the same model, published append-only."""

import json

import numpy as np
import pytest

from calbot_model import bet, daily, model, prior as prior_mod, publish, run
from conftest import MODEL, read


@pytest.fixture(scope="module")
def pre(seasons, settings):
    log = read(MODEL / "data" / "2027" / "season_log.json")
    belief = prior_mod.belief(663728, 2027, seasons, settings)
    b = bet.load(MODEL / "config" / "bet_2027.json")
    records = read(MODEL / "config" / "records.json")["records"]
    return log, belief, b, records


def test_seed_rule():
    assert daily.seed_for_date("2026-12-01") == daily.seed_for_date("2026-12-01")
    assert daily.seed_for_date("2026-12-01") != daily.seed_for_date("2026-12-02")
    with pytest.raises(ValueError):
        daily.seed_for_date("2026-13-01")


def test_same_date_same_season(pre):
    log, belief, b, records = pre
    one = run.compute(log, b, records, belief, simulations=2000, run_id="2026-12-01T00-00-00Z", season_of_the_day="2026-12-01")
    two = run.compute(log, b, records, belief, simulations=2000, run_id="2026-12-01T01-00-00Z", season_of_the_day="2026-12-01")
    assert one["season_of_the_day"]["games"] == two["season_of_the_day"]["games"]
    other = run.compute(log, b, records, belief, simulations=2000, run_id="2026-12-01T02-00-00Z", season_of_the_day="2026-12-02")
    assert other["season_of_the_day"]["games"] != one["season_of_the_day"]["games"]


def test_season_adds_up(pre, validate):
    log, belief, b, records = pre
    s = run.compute(log, b, records, belief, simulations=2000, run_id="2026-12-01T00-00-00Z",
                    season_of_the_day="2026-12-01")["season_of_the_day"]
    validate("season_of_the_day", s)
    assert len(s["games"]) == log["team_games"]
    assert sum(m["hr"] for m in s["months"]) == s["total"] == s["games"][-1]["cum_hr"]
    assert sum(m["games"] for m in s["months"]) == log["team_games"]
    assert s["months"][0]["month"].endswith("-04")  # March folds into April
    assert all(g["simulated"] for g in s["games"])  # preseason: nothing real yet
    assert all(g["hr"] == 0 for g in s["games"] if not g["played"])
    guesses = {x["name"]: x["guess"] for x in b["bettors"]}
    best = min(abs(v - s["total"]) for v in guesses.values())
    assert all(abs(guesses[n] - s["total"]) == best for n in s["closest"])


def test_daily_draws_follow_the_model(pre):
    # Many days' totals should look like the run's own distribution (same mean, roughly).
    log, belief, b, records = pre
    state = model.game_states(log)[-1]
    p = belief
    finals = model.simulate(state, p, 20000, np.random.default_rng(1))
    days = [daily.draw_games(log, state, p, np.random.default_rng(daily.seed_for_date(f"2027-01-{d:02d}")))[-1]["cum_hr"]
            for d in range(1, 29)] + \
           [daily.draw_games(log, state, p, np.random.default_rng(k))[-1]["cum_hr"] for k in range(400)]
    assert abs(np.mean(days) - finals.mean()) < 1.5


def test_publish_keeps_seasons_and_days(tmp_path, pre, log2025, belief2025, bet2025, records, validate):
    log, belief, b, _ = pre
    r2025 = run.compute(log2025, bet2025, records, belief2025, through_game=10, simulations=500, run_id="2026-11-01T00-00-00Z")
    publish.publish(tmp_path, r2025)
    # An older latest.json without `seasons` gets backfilled from the run it points to.
    latest_path = tmp_path / "latest.json"
    old = json.loads(latest_path.read_text())
    old.pop("seasons")
    latest_path.write_text(json.dumps(old))

    r2027 = run.compute(log, b, records, belief, simulations=500, run_id="2026-12-01T00-00-00Z", season_of_the_day="2026-12-01")
    latest = publish.publish(tmp_path, r2027)
    validate("latest", latest)
    assert latest["run_id"] == "2026-12-01T00-00-00Z"
    assert latest["seasons"]["2025"]["run_id"] == "2026-11-01T00-00-00Z"
    assert latest["seasons"]["2027"] == {"run_id": "2026-12-01T00-00-00Z", "updated_at": latest["updated_at"],
                                         "season_of_the_day": "2026-12-01"}
    run_dir = tmp_path / "runs" / "2026-12-01T00-00-00Z"
    validate("season_of_the_day", json.loads((run_dir / "season_of_the_day.json").read_text()))
    validate("odds", json.loads((run_dir / "odds.json").read_text()))

    # A second run the same day doesn't add or change that day's entry.
    again = run.compute(log, b, records, belief, simulations=500, run_id="2026-12-01T06-00-00Z", season_of_the_day="2026-12-01")
    publish.publish(tmp_path, again)
    days = json.loads((tmp_path / "seasons_of_the_day.json").read_text())
    validate("seasons_of_the_day", days)
    assert [d["date"] for d in days["days"]] == ["2026-12-01"]
    assert days["days"][0]["run_id"] == "2026-12-01T00-00-00Z"


def test_a_drought_is_noted_once():
    def g(n, date, hr):
        return {"team_game": n, "date": date, "opponent": "Houston Astros", "simulated": True, "played": True, "hr": hr, "cum_hr": 0}
    games = [g(1, "2027-04-01", 1)] + [g(i, f"2027-04-{i + 14:02d}", 0) for i in range(2, 17)] + \
            [g(i, f"2027-05-{i - 16:02d}", 0) for i in range(17, 23)] + [g(23, "2027-05-07", 1)]
    cum = 0
    for x in games:
        cum += x["hr"]
        x["cum_hr"] = cum
    rows = daily.months(games, [], [])
    notes = [n for r in rows for n in r["notes"]]
    assert notes == ["Goes 21 games without a home run (Apr 16 to May 6)."]
    assert [r["month"] for r in rows if r["notes"]] == ["2027-05"]
