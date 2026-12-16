"""Command-line entry point (`calbot-model`).

    calbot-model fetch --season 2025      MLB API -> data/<season>/season_log.json and prior.json, then checks
    calbot-model check --season 2025      run the data checks on the saved data
    calbot-model run --season 2025        simulate and publish to outputs/ (contract layout)
    calbot-model run --season 2027 --season-of-the-day today
                                          preseason run plus today's simulated season
    calbot-model fetch-league --from 2013 --to 2026   every hitter's season totals -> data/league/
    calbot-model backtest --tune          grid-search the model's settings, save config/models.json
    calbot-model backtest --out DIR       score the model on past seasons, write DIR/backtest.json
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import backtest as backtest_mod, bet as bet_mod, checks, league as league_mod, model, prior as prior_mod, publish, run, season as season_mod

ROOT = Path(__file__).resolve().parents[2]  # model/
DATA, CONFIG = ROOT / "data", ROOT / "config"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def _check(season: int, log: dict, prior: dict) -> bool:
    errors = checks.run_all(log, prior, DATA / str(season) / "known_facts.json")
    for e in errors:
        print(f"check failed: {e}", file=sys.stderr)
    if not errors:
        g = log["games"]
        print(f"checks passed: {g[-1]['cum_hr'] if g else 0} HR in {sum(x['played'] for x in g)} of {len(g)} team games")
    return not errors


def cmd_fetch(args) -> int:
    bet = bet_mod.load(CONFIG / f"bet_{args.season}.json")
    log, prior = season_mod.fetch(args.season, bet["player_id"], bet["team_id"])
    ok = _check(args.season, log, prior)
    if not ok and not args.force:
        print("not saving data that fails checks (use --force to save anyway)", file=sys.stderr)
        return 1
    d = DATA / str(args.season)
    _write(d / "season_log.json", log)
    _write(d / "prior.json", prior)
    print(f"saved {d / 'season_log.json'} (data_hash {log['data_hash'][:12]})")
    return 0 if ok else 1


def cmd_check(args) -> int:
    d = DATA / str(args.season)
    return 0 if _check(args.season, _read(d / "season_log.json"), _read(d / "prior.json")) else 1


def cmd_run(args) -> int:
    d = DATA / str(args.season)
    log, prior = _read(d / "season_log.json"), _read(d / "prior.json")
    if not _check(args.season, log, prior):
        return 1
    bet = bet_mod.load(CONFIG / f"bet_{args.season}.json")
    records = _read(CONFIG / "records.json")["records"]
    day = args.season_of_the_day
    if day == "today":
        day = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    belief = _belief(args.season, bet)
    result = run.compute(log, bet, records, belief, through_game=args.through_game,
                         simulations=args.simulations, run_id=args.run_id, season_of_the_day=day)
    latest = publish.publish(Path(args.out), result)
    o = result["odds"]
    print(f"published run {latest['run_id']} to {args.out}: through game {o['through_game']}, {o['hr']} HR, "
          f"median final {o['percentiles']['p50']}, last_event_id {latest['last_event_id']}")
    for b in o["bettors"]:
        print(f"  {b['name']:<10} {b['guess']:>3}  {b['win_prob']:6.1%}")
    s = result.get("season_of_the_day")
    if s:
        print(f"season of the day {s['date']}: {s['total']} HR, closest {', '.join(s['closest'])} "
              f"({s['rarity']['within_2']:.0%} of simulations end within two)")
    return 0


def models_config() -> dict:
    return _read(CONFIG / "models.json")


def _belief(season: int, bet: dict):
    """The starting belief for this season, from the league files and config/models.json."""
    s = prior_mod.Settings.from_config(models_config())
    return prior_mod.belief(bet["player_id"], season, prior_mod.load_league(DATA, season, s), s)


def cmd_fetch_league(args) -> int:
    facts = _read(DATA / "league" / "known_facts.json")["league_hr"] if (DATA / "league" / "known_facts.json").exists() else {}
    bad = False
    for y in range(args.from_season, args.to_season + 1):
        doc = league_mod.fetch(y)
        errors = league_mod.check(doc)
        if str(y) in facts and doc["league"]["hr"] != facts[str(y)]:
            errors.append(f"{y}: league home runs {doc['league']['hr']}, reporting says {facts[str(y)]}")
        for e in errors:
            print(f"check failed: {e}", file=sys.stderr)
        if errors:
            bad = True
            continue
        path = DATA / "league" / f"{y}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{y}: {len(doc['players'])} hitters, {doc['league']['hr']} HR, {doc['league']['hr_per_pa']:.4f} HR/PA")
    return 1 if bad else 0


def cmd_backtest(args) -> int:
    seasons = backtest_mod.load_all(DATA)
    if args.tune:
        print(f"tuning on {backtest_mod.TRAIN} ({len(backtest_mod.targets(seasons, backtest_mod.TRAIN))} player-seasons)")
        best, _ = backtest_mod.tune(seasons)
        settings = best
    else:
        settings = prior_mod.Settings.from_config(models_config())
    doc = backtest_mod.run(seasons, settings)
    for split in ("train", "test"):
        x = doc[split]
        print(f"  {split:<6} n={x['n']}  log {x['log_score']:.4f}  50% range {x['cover_50']:.0%}  "
              f"90% range {x['cover_90']:.0%}  median off by {x['median_error']:.2f}")
    if args.tune:
        cfg = {
            "note": "Written by calbot-model backtest --tune: the settings with the best mean log score on the "
                    "training seasons. The test seasons are scored after, never used to choose.",
            "tuned": {"train_seasons": backtest_mod.TRAIN, "test_seasons": backtest_mod.TEST,
                      "train_log_score": doc["train"]["log_score"], "test_log_score": doc["test"]["log_score"]},
            **settings.to_config(),
        }
        (CONFIG / "models.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        print(f"saved config/models.json: {settings.to_config()}")
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "backtest.json").write_text(backtest_mod.dumps(doc) + "\n", encoding="utf-8")
        print(f"wrote {out / 'backtest.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="calbot-model")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="fetch the season from the MLB API and check it")
    f.add_argument("--season", type=int, required=True)
    f.add_argument("--force", action="store_true", help="save even if checks fail")
    f.set_defaults(func=cmd_fetch)

    c = sub.add_parser("check", help="run data checks on saved data")
    c.add_argument("--season", type=int, required=True)
    c.set_defaults(func=cmd_check)

    r = sub.add_parser("run", help="simulate and publish outputs")
    r.add_argument("--season", type=int, required=True)
    r.add_argument("--through-game", type=int, help="game state to run as of (default: every final game)")
    r.add_argument("--simulations", type=int, default=model.DEFAULT_SIMULATIONS)
    r.add_argument("--out", default=str(ROOT / "outputs"))
    r.add_argument("--run-id", help="override the run id (default: current UTC time)")
    r.add_argument("--season-of-the-day", metavar="DATE",
                   help="also draw the season of the day for DATE (YYYY-MM-DD, or 'today' in Pacific time)")
    r.set_defaults(func=cmd_run)

    fl = sub.add_parser("fetch-league", help="fetch every hitter's season totals (the model and the backtest need them)")
    fl.add_argument("--from", dest="from_season", type=int, required=True)
    fl.add_argument("--to", dest="to_season", type=int, required=True)
    fl.set_defaults(func=cmd_fetch_league)

    bt = sub.add_parser("backtest", help="score the model on past seasons")
    bt.add_argument("--tune", action="store_true", help="grid-search the model's settings and save config/models.json")
    bt.add_argument("--out", help="write backtest.json here (e.g. the published outputs folder)")
    bt.set_defaults(func=cmd_backtest)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
