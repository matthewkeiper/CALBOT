"""The simulation model: a home-run rate and a playing-time share, both updated after every game.

The starting belief (a Belief, built in prior.py from recent seasons and the league rate,
with settings picked by the backtest) says what he's likely to do per plate appearance and
how often he'll play. For a game state (team games completed so far):

- Home runs per plate appearance ~ Gamma posterior: prior mean x strength, plus his HR and PA so far.
- Share of team games he plays ~ Beta posterior.
- Plate appearances per game played: the prior's, updated with his games so far.
- Each simulation draws a rate and a share, then games left he plays ~ Binomial, and home
  runs in them ~ Poisson(rate x PA per game x games).

This follows the prototype (web/prototype/build_data.py) with one change: the
prototype treated every one of 162 games as a game he played. With the real log
we know he sat out 3, so the model now also accounts for days off.
"""

import hashlib
from dataclasses import dataclass, field

import numpy as np

DEFAULT_SIMULATIONS = 20_000


@dataclass(frozen=True)
class Belief:
    """What the model believes before this season's games."""

    rate: float  # prior mean home runs per plate appearance
    rate_strength: float  # plate appearances of evidence the prior rate is worth
    share: float  # prior mean share of team games he plays
    share_strength: float  # team games of evidence the share is worth
    pa_per_game: float  # plate appearances per game played
    ppg_strength: float  # games of evidence for pa_per_game
    detail: dict = field(default_factory=dict, compare=False, hash=False)  # for odds.json's model block


@dataclass(frozen=True)
class GameState:
    through_game: int  # team games completed
    hr: int  # home runs so far
    games_played: int  # games he appeared in so far
    team_games: int  # games on the schedule
    pa: int = 0  # plate appearances so far

    @property
    def remaining(self) -> int:
        return self.team_games - self.through_game


def game_states(season_log: dict, through_game: int | None = None) -> list[GameState]:
    """Game states 0..through_game (default: every final game)."""
    games = season_log["games"]
    n_final = sum(1 for g in games if g["final"])
    if any(not g["final"] for g in games[:n_final]):
        raise ValueError("final games must come first in the season log")
    last = n_final if through_game is None else through_game
    if not 0 <= last <= n_final:
        raise ValueError(f"through_game must be between 0 and {n_final}, got {last}")
    states = [GameState(0, 0, 0, len(games))]
    hr = gp = pa = 0
    for g in games[:last]:
        hr += g["hr"]
        gp += g["played"]
        pa += g["pa"]
        states.append(GameState(g["team_game"], hr, gp, len(games), pa))
    return states


def seed_for(season: int, through_game: int) -> int:
    """Fixed rule: first 8 bytes of SHA-256 of "<season>:<through_game>". Same state, same draws."""
    return int.from_bytes(hashlib.sha256(f"{season}:{through_game}".encode()).digest()[:8], "big")


def posterior(state: GameState, belief: Belief) -> tuple[float, float, float, float, float]:
    """(Gamma shape, Gamma rate) for HR per PA, (Beta a, Beta b) for the playing share,
    and plate appearances per game played."""
    a = belief.rate * belief.rate_strength + state.hr
    b = belief.rate_strength + state.pa
    sat_out = state.through_game - state.games_played
    sa = belief.share * belief.share_strength + state.games_played
    sb = (1 - belief.share) * belief.share_strength + sat_out
    ppg = (belief.pa_per_game * belief.ppg_strength + state.pa) / (belief.ppg_strength + state.games_played)
    return a, b, sa, sb, ppg


def simulate(state: GameState, belief: Belief, n: int, rng: np.random.Generator) -> np.ndarray:
    """Final season totals for n simulated seasons from this game state."""
    a, b, sa, sb, ppg = posterior(state, belief)
    rate = rng.gamma(a, 1 / b, n)
    share = rng.beta(sa, sb, n)
    games_left = rng.binomial(state.remaining, share)
    return state.hr + rng.poisson(rate * ppg * games_left)


def percentiles(finals: np.ndarray) -> dict:
    p5, p50, p95 = np.percentile(finals, [5, 50, 95], method="inverted_cdf")
    return {"p5": int(p5), "p50": int(p50), "p95": int(p95)}


def histogram(finals: np.ndarray) -> tuple[int, list[float]]:
    """(start, probs): probs[i] is the share of simulations ending on start + i."""
    start = int(finals.min())
    counts = np.bincount(finals - start)
    return start, [round(float(c), 5) for c in counts / len(finals)]
