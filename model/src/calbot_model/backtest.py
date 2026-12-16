"""Backtest: project past seasons of top home run hitters with the model and score them.

Selection: for each target season Y, the top TOP_N hitters by home runs in Y-1. Choosing by
the season *before* means nobody is picked because of the season being projected. A player
who doesn't appear in Y at all counts as 0 home runs: missing a season is a real outcome
the playing-time part of the model is supposed to allow for.

Each player-season is projected from before Opening Day (game state 0) and scored on:
- log score: mean log probability the projection gave the actual total (higher is better;
  a proper scoring rule, so it rewards honest uncertainty, not just a good median),
- coverage of the 50% and 90% ranges (should be near 50% and 90%),
- mean absolute error of the median,
- PIT: where the actual total fell in the projection (uniform when calibrated).
"""

import hashlib
import itertools
import json
from datetime import datetime, timezone

import numpy as np

from . import __version__, league as league_mod, model, prior

SCHEMA = 1
TOP_N = 100
TRAIN = [2016, 2017, 2018, 2019, 2021, 2022]  # 2020 (60 games) is never a target
TEST = [2023, 2024, 2025, 2026]
SIMS = 4000
PIT_BINS = 10

GRID = {
    "weights": [(5, 4, 3), (3, 2, 1), (2, 1, 0), (1, 0, 0)],
    "regression_pa": [600, 1200, 2400],
    "rate_strength_pa": [100, 200, 400],
    "share_strength": [1, 2, 4, 8],
    "availability": [0.85, 0.9, 0.95, 1.0],
}


def _seed(*parts) -> int:
    return int.from_bytes(hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:8], "big")


def targets(seasons: dict[int, dict], years) -> list[dict]:
    out = []
    for y in years:
        prev = seasons[y - 1]["players"].values()
        top = sorted(prev, key=lambda p: (-p["hr"], p["id"]))[:TOP_N]
        for p in top:
            cur = seasons[y]["players"].get(p["id"])
            out.append({"season": y, "id": p["id"], "name": p["name"], "actual": cur["hr"] if cur else 0,
                        "games": cur["games_played"] if cur else 0})
    return out


def project(t: dict, belief: model.Belief, seasons: dict[int, dict], sims: int = SIMS) -> np.ndarray:
    state = model.GameState(0, 0, 0, seasons[t["season"]]["team_games"])
    # Same seed for every setting tried: differences come from the settings, not the luck of the draw.
    return model.simulate(state, belief, sims, np.random.default_rng(_seed("backtest", t["season"], t["id"])))


def score(finals: np.ndarray, actual: int) -> dict:
    n = len(finals)
    p_eq = np.count_nonzero(finals == actual) / n
    p_lt = np.count_nonzero(finals < actual) / n
    q = np.percentile(finals, [5, 25, 50, 75, 95], method="inverted_cdf")
    return {
        "log": float(np.log(max(p_eq, 0.5 / n))),
        "c50": bool(q[1] <= actual <= q[3]),
        "c90": bool(q[0] <= actual <= q[4]),
        "err": abs(float(q[2]) - actual),
        "pit": p_lt + p_eq / 2,
        "p5": int(q[0]), "p50": int(q[2]), "p95": int(q[4]),
    }


def summarize(scores: list[dict]) -> dict:
    pit = np.histogram([s["pit"] for s in scores], bins=PIT_BINS, range=(0, 1))[0]
    n = len(scores)
    return {
        "n": n,
        "log_score": round(float(np.mean([s["log"] for s in scores])), 4),
        "cover_50": round(sum(s["c50"] for s in scores) / n, 4),
        "cover_90": round(sum(s["c90"] for s in scores) / n, 4),
        "median_error": round(float(np.mean([s["err"] for s in scores])), 3),
        "pit": [round(int(c) / n, 4) for c in pit],
    }


def load_all(data_dir) -> dict[int, dict]:
    years = range(min(TRAIN) - 3, max(TEST) + 1)
    seasons = league_mod.load(data_dir, years)
    missing = [y for y in years if y not in seasons]
    if missing:
        raise ValueError(f"missing league data for {missing}; run calbot-model fetch-league")
    return seasons


def tune(seasons: dict[int, dict], sims: int = 2000, log=print) -> tuple["prior.Settings", list[dict]]:
    """Grid search on the training seasons; returns the best settings by mean log score."""
    ts = targets(seasons, TRAIN)
    results = []
    for w, r, k, sh, av in itertools.product(*GRID.values()):
        s = prior.Settings(w, r, k, sh, av)
        logs = [score(project(t, prior.belief(t["id"], t["season"], seasons, s), seasons, sims), t["actual"])["log"]
                for t in ts]
        results.append({"settings": s.to_config(), "log_score": float(np.mean(logs))})
    results.sort(key=lambda x: -x["log_score"])
    for x in results[:5]:
        log(f"  {x['log_score']:.4f}  {x['settings']}")
    return prior.Settings.from_config(results[0]["settings"]), results


def run(seasons: dict[int, dict], s: "prior.Settings", sims: int = SIMS) -> dict:
    """Score the model (with settings s) on the training and test seasons."""
    rows, by = [], {"train": [], "test": []}
    for split, years in (("train", TRAIN), ("test", TEST)):
        for t in targets(seasons, years):
            sc = score(project(t, prior.belief(t["id"], t["season"], seasons, s), seasons, sims), t["actual"])
            by[split].append(sc)
            rows.append({"season": t["season"], "id": t["id"], "name": t["name"], "actual": t["actual"], "split": split,
                         **{k: sc[k] for k in ("p5", "p50", "p95")}})
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_version": __version__,
        "selection": f"top {TOP_N} by home runs in the season before each target; absent seasons count as 0",
        "train_seasons": TRAIN,
        "test_seasons": TEST,
        "simulations": sims,
        "settings": s.to_config(),
        "train": summarize(by["train"]),
        "test": summarize(by["test"]),
        "rows": rows,
    }


def dumps(doc: dict) -> str:
    return json.dumps(doc, separators=(",", ":"))
