"""Season of the day (PLAN.md section 6): one simulated version of the rest of the season,
seeded from the date, drawn from the same model as the run's odds.

The run's odds play out the remaining games in aggregate (Binomial games played, then
Poisson home runs). Here the same draws happen one game at a time, so the season has a
path to show: a rate and a playing share from the posterior, then for each game left,
played ~ Bernoulli(share) and home runs ~ Poisson(rate). That's the same distribution for
the final total, just with the game-by-game detail kept.
"""

import hashlib
from datetime import date as Date

import numpy as np

from . import model

SCHEMA = 1
WORDS = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}
DROUGHT_NOTE = 12  # games played without a home run before a drought is worth a note


def seed_for_date(day: str) -> int:
    """Fixed rule: first 8 bytes of SHA-256 of the date string ("2026-12-01"), big-endian."""
    Date.fromisoformat(day)  # rejects anything that isn't a real date
    return int.from_bytes(hashlib.sha256(day.encode()).digest()[:8], "big")


def draw_games(season_log: dict, state: model.GameState, belief: model.Belief, rng: np.random.Generator) -> list[dict]:
    """Every team game: the real ones through state.through_game, then one simulated rest of season."""
    a, b, sa, sb, ppg = model.posterior(state, belief)
    rate = rng.gamma(a, 1 / b) * ppg  # home runs per game played
    share = rng.beta(sa, sb)
    out, cum = [], 0
    for g in season_log["games"]:
        real = g["team_game"] <= state.through_game
        if real:
            played, hr = g["played"], g["hr"]
        else:
            played = bool(rng.random() < share)
            hr = int(rng.poisson(rate)) if played else 0
        cum += hr
        out.append({"team_game": g["team_game"], "date": g["date"], "opponent": g["opponent"],
                    "simulated": not real, "played": played, "hr": hr, "cum_hr": cum})
    return out


def _md(day: str) -> str:
    d = Date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def _month(day: str) -> str:
    # March's handful of games count in April, as on the season chart.
    return day[:7] if day[5:7] != "03" else day[:5] + "04"


def months(games: list[dict], bettors: list[dict], records: list[dict]) -> list[dict]:
    """Month rows with plain-sentence notes: multi-homer games, droughts, records and guesses passed."""
    rows: dict[str, dict] = {}
    # Droughts: runs of games played without a home run. Each gets one note, at its full
    # length, in the month it ends (the next home run or the end of the season).
    drought, start, end = 0, None, None

    def close_drought():
        if drought >= DROUGHT_NOTE:
            rows[_month(end)]["notes"].append(f"Goes {drought} games without a home run ({_md(start)} to {_md(end)}).")

    prev = 0
    for g in games:
        m = rows.setdefault(_month(g["date"]), {"month": _month(g["date"]), "hr": 0, "cum_hr": 0,
                                                "games": 0, "played": 0, "notes": []})
        m["games"] += 1
        m["hr"] += g["hr"]
        m["cum_hr"] = g["cum_hr"]
        if g["played"]:
            m["played"] += 1
            if g["hr"]:
                close_drought()
                drought, start, end = 0, None, None
            else:
                drought += 1
                start, end = start or g["date"], g["date"]
        if g["hr"] >= 2:
            m["notes"].append(f"{WORDS.get(g['hr'], str(g['hr']))} homers on {_md(g['date'])} against the {g['opponent']}.")
        total = g["cum_hr"]
        for r in records:
            hit = total > r["mark"] if r["trigger"] == "pass" else total >= r["mark"]
            was = prev > r["mark"] if r["trigger"] == "pass" else prev >= r["mark"]
            if hit and not was:
                verb = "Passes" if r["trigger"] == "pass" else "Reaches"
                m["notes"].append(f"{verb} {r['label']} on {_md(g['date'])}.")
        for bt in bettors:
            if prev <= bt["guess"] < total:
                m["notes"].append(f"Passes {bt['name']}'s guess of {bt['guess']} on {_md(g['date'])}.")
        prev = total
    close_drought()
    return list(rows.values())


def closest(total: int, bettors: list[dict]) -> list[str]:
    d = [abs(b["guess"] - total) for b in bettors]
    return [b["name"] for b, x in zip(bettors, d) if x == min(d)]


def build(*, day: str, run_id: str, model_version: str, season_log: dict, state: model.GameState,
          belief: model.Belief, finals: np.ndarray, bettors: list[dict], records: list[dict]) -> dict:
    seed = seed_for_date(day)
    games = draw_games(season_log, state, belief, np.random.default_rng(seed))
    total = games[-1]["cum_hr"] if games else 0
    return {
        "schema": SCHEMA,
        "run_id": run_id,
        "model_version": model_version,
        "season": season_log["season"],
        "date": day,
        "seed": str(seed),
        "data_hash": season_log["data_hash"],
        "through_game": state.through_game,
        "total": total,
        "closest": closest(total, bettors),
        "rarity": {
            "within_2": round(float(np.mean(np.abs(finals - total) <= 2)), 5),
            "at_or_below": round(float(np.mean(finals <= total)), 5),
        },
        "months": months(games, bettors, records),
        "games": games,
    }
