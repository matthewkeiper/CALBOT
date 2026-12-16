# CALBOT Model

The Python model: collects data from the MLB Stats API, runs the simulations, tracks the bet, detects events, and publishes the outputs described in `../contract/`. See `../docs/PLAN.md` sections 2, 3, 6 and 7, and the root `../CLAUDE.md`.

**State:** v0.3.0. One model with backtested settings, real MLB API data, bet scoring, events, the season of the day and atomic publishing all work and are tested. Bettors are still stand-ins (roadmap step 2).

## Layout

```
pyproject.toml            package calbot-model, CLI entry point calbot-model
config/
  bet_2025.json           the bet: player, team, stat, rule, bettors (data, not code)
  bet_2027.json           2027 bet; stand-in guesses until the group sends theirs
  records.json            marks that trigger "record" events (Perez 48, Mantle 54, ...)
  models.json             the model's settings; written by `backtest --tune`
data/2025/
  season_log.json         saved MLB API data in the contract's season_log format (committed snapshot)
  prior.json              2024 totals that set the prior
  known_facts.json        facts from reporting, checked against the API data
data/2027/                2027 schedule (no games yet) and the 2026 prior; no known facts yet
data/league/<season>.json every hitter's season totals 2013-2026 (the prior's blend and the backtest)
data/league/known_facts.json  MLB-wide home run totals from reporting, checked on fetch
src/calbot_model/
  mlb.py                  API URLs and fetching
  season.py               API responses -> season log (one row per team game) and prior
  checks.py               invariants + known facts
  model.py                Belief (the starting point), game states, seed rule, posterior, simulation
  prior.py                the Belief: blend of recent seasons per PA, league regression, availability
  league.py               league-wide season files: fetch, check, load
  backtest.py             project past top hitters; score, tune
  bet.py                  load the bet config, closest-wins-ties-split scoring
  events.py               home runs, multi-homer games, records, lead changes
  daily.py                season of the day: date seed, one game-by-game draw, month notes
  run.py                  one run: every game state through the current one
  publish.py              contract layout, atomic writes, append-only events
  cli.py                  fetch / check / run / fetch-league / backtest
tests/                    pytest; validates outputs against ../contract/schema
```

## Working here

Run from this folder (Python 3.11+):

```
python -m venv .venv
.venv\Scripts\activate        # Windows; source .venv/bin/activate elsewhere
pip install -e ".[dev]"
pytest

calbot-model fetch --season 2025          # MLB API -> data/2025/, refuses to save if checks fail
calbot-model check --season 2025
calbot-model run --season 2025 --out outputs [--through-game 97] [--simulations 20000]
calbot-model fetch --season 2027          # schedule + 2026 prior
calbot-model run --season 2027 --out outputs --season-of-the-day today   # 'today' is Pacific time
calbot-model fetch-league --from 2013 --to 2026   # league files; checks league totals
calbot-model backtest --out outputs       # score the model with the saved settings -> backtest.json
calbot-model backtest --tune              # re-pick the settings (~2 min); rewrites config/models.json
```

`outputs/` is gitignored; outputs get published elsewhere (PLAN.md section 3).

## The model

- One row per **team** game. Cal sat out 3 of the Mariners' 162 games in 2025 (team games 64, 86, 102), so "his game 77" is team game 78. The milestones in reporting count his games.
- Home runs per **plate appearance** ~ Gamma posterior. Prior mean: recent seasons blended newest-first, plus
  `regression_pa` PA at the league rate; held as firmly as `rate_strength_pa` PA of evidence. Each game adds its HR and PA.
- Playing share ~ Beta posterior: the same blend of games / team games, times `availability`, worth `share_strength` games.
- PA per game played: the same blend, worth 81 games, updated as he plays.
- Each simulation: draw rate and share, games left ~ Binomial, home runs ~ Poisson(rate x PA per game x games). 20,000 per game state.
- Seed per game state: first 8 bytes of SHA-256 of `"<season>:<through_game>"`. Same data and version give identical outputs.
- Season of the day: seed is the first 8 bytes of SHA-256 of the date (`"2026-12-01"`). It draws a rate and share from the same posterior (`model.posterior`), then plays each remaining game (played ~ Bernoulli, HR ~ Poisson(rate x PA per game)). Same distribution for the total as the run's odds; the tests check the two agree.
- Settings (config/models.json) have the best mean log score on 2016-2022 (top 100 HR hitters of the season before each target). On held-out 2023-2026, 90% ranges caught 97% (a bit too wide) and 50% ranges 66%. Weights 2/1/0, 3/2/1 and 1/0/0 are within noise of each other; 5/4/3 scored a little worse.
- The playing-time setting sits at the edge of the grid (very loose): next-season playing time for top hitters has a long injury tail that a Beta can only cover by being wide. A mixture (healthy vs. hurt) would fit better; that's the next model improvement.
- Cal: 2025 preseason median 26 (90% range 5-49); 2027 preseason median 27 (3-54).
- `data/<season>/prior.json` (last season's totals) is still fetched and checked against known facts, but the model's prior comes from the league files.
- Bump `__version__` whenever outputs change for the same data (the season of the day's reproducibility depends on it). 0.3.0 is the one-model version; 0.1 and 0.2 had a last-season-only "Lite" model.

## Rules

- The outputs must match `../contract/`. Change the contract first, then the code. Tests validate against the schemas.
- Publishing is atomic: run folder, then `events.json`, then `latest.json` last. Each file is written to a temp name and renamed.
- Events have stable keys; a rerun never republishes or renumbers an event.
- The bet (players, guesses, rules, stat) is a config file the model reads, not code.
- Seeded draws (season of the day): the seed comes from the date by a fixed rule; record seed, model version and data snapshot (`data_hash`) with every published season.
- Add data checks with every data change (`data/<season>/known_facts.json`).
- Consumers never import this package. Don't add code here that `web/` or `whatsapp/` would call directly.

## Known gaps

- Lead-change events follow the favorite game by game, so close races flip a lot (7 changes between Big Mike and Me in April and May 2025). The bot may want a margin before announcing.
- Odds and distribution files carry the full history of game states; about 75 KB together for a full season. Fine for now.
- The 2026 prior (23 HR, 126 games) has no hand-entered known facts to check it against yet; add `data/2027/known_facts.json` with a `prior` check from reporting.
