"""Every MLB hitter's season totals, one file per season (data/league/<season>.json).

The model's prior needs a player's recent seasons and each season's league home run
rate; the backtest needs the same for hundreds of players. One API call per season
covers both: the stats endpoint returns one row per player (traded players combined).
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from . import mlb

SCHEMA = 1
# Regular-season team games. 2020 was cut to 60 by the pandemic.
TEAM_GAMES = {2020: 60}


def team_games(season: int) -> int:
    return TEAM_GAMES.get(season, 162)


def build(season: int, resp: dict, url: str, fetched_at: str) -> dict:
    splits = resp["stats"][0]["splits"] if resp.get("stats") else []
    players = []
    for s in splits:
        st = s["stat"]
        if not st.get("plateAppearances"):
            continue
        players.append({
            "id": s["player"]["id"],
            "name": s["player"]["fullName"],
            "age": st.get("age"),
            "games_played": st["gamesPlayed"],
            "pa": st["plateAppearances"],
            "hr": st["homeRuns"],
        })
    players.sort(key=lambda p: p["id"])
    if len({p["id"] for p in players}) != len(players):
        raise ValueError(f"{season}: duplicate player ids")
    hr, pa = sum(p["hr"] for p in players), sum(p["pa"] for p in players)
    return {
        "schema": SCHEMA,
        "season": season,
        "team_games": team_games(season),
        "league": {"hr": hr, "pa": pa, "hr_per_pa": round(hr / pa, 6)},
        "source": {"url": url, "fetched_at": fetched_at},
        "players": players,
    }


def fetch(season: int) -> dict:
    url = mlb.league_stats_url(season)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return build(season, mlb.get_json(url, timeout=90), url, now)


def check(doc: dict) -> list[str]:
    """Sanity checks: a full season has thousands of home runs and a sensible league rate."""
    errors = []
    lg = doc["league"]
    full = doc["team_games"] == 162
    if full and not 4000 <= lg["hr"] <= 7000:
        errors.append(f"{doc['season']}: league home runs {lg['hr']} look wrong for a full season")
    if not 0.015 <= lg["hr_per_pa"] <= 0.045:
        errors.append(f"{doc['season']}: league HR per PA {lg['hr_per_pa']} looks wrong")
    if len(doc["players"]) < 400:
        errors.append(f"{doc['season']}: only {len(doc['players'])} hitters")
    return errors


def load(data_dir: Path, seasons) -> dict[int, dict]:
    """{season: {"team_games", "hr_per_pa", "players": {id: row}}} for the seasons that exist on disk."""
    out = {}
    for y in seasons:
        p = Path(data_dir) / "league" / f"{y}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        out[y] = {"team_games": d["team_games"], "hr_per_pa": d["league"]["hr_per_pa"],
                  "players": {r["id"]: r for r in d["players"]}}
    return out
