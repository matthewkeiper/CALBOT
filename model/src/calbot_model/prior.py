"""The model's starting belief: a blend of recent seasons, per plate appearance.

- Home runs per PA: last three seasons weighted newest-first (Marcel-style, e.g. 5/4/3),
  plus `regression_pa` plate appearances at the league rate, so one huge (or awful)
  season can't carry the projection alone. Seasons he didn't play are skipped.
- How firm that belief is (`rate_strength_pa`) is a separate setting from how much he played.
- Playing share: the same weights over games played / team games, times `availability`
  (regulars play less the next season on average: injuries, age, lost jobs), worth
  `share_strength` games.
- PA per game played: the same weights, worth `ppg_strength` games, updated as he plays.

The settings come from the backtest (backtest.py) and live in config/models.json.
"""

from dataclasses import dataclass

from . import league as league_mod
from .model import Belief


@dataclass(frozen=True)
class Settings:
    weights: tuple[float, ...]  # newest season first
    regression_pa: float
    rate_strength_pa: float
    share_strength: float
    availability: float = 1.0
    ppg_strength: float = 81.0

    @classmethod
    def from_config(cls, d: dict) -> "Settings":
        return cls(tuple(d["weights"]), d["regression_pa"], d["rate_strength_pa"], d["share_strength"],
                   d.get("availability", 1.0), d.get("ppg_strength", 81.0))

    def to_config(self) -> dict:
        return {"weights": list(self.weights), "regression_pa": self.regression_pa,
                "rate_strength_pa": self.rate_strength_pa, "share_strength": self.share_strength,
                "availability": self.availability, "ppg_strength": self.ppg_strength}


def belief(player_id: int, season: int, seasons: dict[int, dict], s: Settings) -> Belief:
    """The belief for player_id going into `season`, from league files for the seasons before it."""
    rows = []
    for k, w in enumerate(s.weights):
        y = season - 1 - k
        lg = seasons.get(y)
        if lg is None:
            raise ValueError(f"no league data for {y}; run calbot-model fetch-league")
        p = lg["players"].get(player_id)
        if p and p["pa"] > 0 and w > 0:
            rows.append({"season": y, "weight": w, "hr": p["hr"], "pa": p["pa"], "games_played": p["games_played"],
                         "team_games": lg["team_games"], "league_hr_per_pa": lg["hr_per_pa"]})
    if not rows:
        raise ValueError(f"player {player_id} has no plate appearances in the {len(s.weights)} seasons before {season}")

    w_hr = sum(r["weight"] * r["hr"] for r in rows)
    w_pa = sum(r["weight"] * r["pa"] for r in rows)
    w_g = sum(r["weight"] * r["games_played"] for r in rows)
    w_tg = sum(r["weight"] * r["team_games"] for r in rows)
    league_rate = sum(r["weight"] * r["pa"] * r["league_hr_per_pa"] for r in rows) / w_pa
    rate = (w_hr + s.regression_pa * league_rate) / (w_pa + s.regression_pa)
    share = min(w_g / w_tg * s.availability, 0.995)
    ppg = w_pa / w_g
    return Belief(
        rate=rate,
        rate_strength=s.rate_strength_pa,
        share=share,
        share_strength=s.share_strength,
        pa_per_game=ppg,
        ppg_strength=s.ppg_strength,
        detail={
            "rate_per_pa": round(rate, 6),
            "rate_strength_pa": s.rate_strength_pa,
            "share": round(share, 6),
            "share_strength": s.share_strength,
            "pa_per_game": round(ppg, 4),
            "league_hr_per_pa": round(league_rate, 6),
            "seasons": rows,
            "settings": s.to_config(),
        },
    )


def load_league(data_dir, season: int, s: Settings) -> dict[int, dict]:
    return league_mod.load(data_dir, range(season - len(s.weights), season))
