# CALBOT output contract

The format the model publishes and every consumer (`web/`, `whatsapp/`, the publisher) reads. Consumers depend on this folder, never on `model/` code. Background and reasoning: `../docs/PLAN.md` sections 2–4.

**Status:** schema version 1. Every file below has a real schema, and the model's tests validate its outputs against them. Later additions are optional fields or new files, so they stay schema 1: `latest.seasons`, `odds.model`, `season_of_the_day`, `seasons_of_the_day` and `backtest`.

## Layout

```
outputs/
  runs/<run_id>/            one folder per model run; never changed after it's written
    odds.json               win probability per bettor
    distribution.json       simulated final totals
    season_log.json         game-by-game stats used for this run
    season_of_the_day.json  (when produced) PLAN.md section 6
  events.json               append-only; each event has an increasing id
  seasons_of_the_day.json   append-only; one entry per published season of the day
  backtest.json             how the model did on past seasons (calbot-model backtest)
  latest.json               pointer to the newest run; written LAST
```

`run_id` is a UTC timestamp safe for paths, e.g. `2026-04-14T02-31-07Z`.

Outputs are published to hosting reachable over HTTPS (a cloud storage bucket, or GitHub Pages for the web side). They aren't committed to this repo.

## Files

### `latest.json`

The pointer. Tiny, short cache time, and the only file consumers poll.

```json
{ "schema": 1, "run_id": "2026-04-14T02-31-07Z", "last_event_id": 412,
  "model_version": "0.3.0", "updated_at": "2026-04-14T02:31:09Z",
  "seasons": { "2025": { "run_id": "2026-11-22T05-54-04Z", "updated_at": "2026-11-22T05:54:06Z" },
               "2027": { "run_id": "2026-12-01T14-00-02Z", "updated_at": "2026-12-01T14:00:05Z",
                         "season_of_the_day": "2026-12-01" } } }
```

`run_id` is the newest run of any season. `seasons` names the newest run for each season, so a page about 2025 keeps finding 2025 after a 2027 run publishes. Pages pick their season from `seasons` and fall back to `run_id` when it's missing (older outputs).

### `runs/<run_id>/odds.json`

One record per run: each bettor's chance to win, the 5th/50th/95th percentiles of the final total, and a timestamp. `model` states the starting belief and the settings behind it (the seasons blended, the league rate, how firm the belief is), so a page can explain the model without copying its code.

### `runs/<run_id>/distribution.json`

Simulated final totals for the run (a histogram: share of simulations ending on each total).

### `runs/<run_id>/season_log.json`

The game-by-game stats the run used.

### `runs/<run_id>/season_of_the_day.json`

When produced: one simulated version of the rest of the season, seeded from the date (first 8 bytes of SHA-256 of `"YYYY-MM-DD"`), with the seed, model version and data snapshot it came from. It's one draw from the same distribution as the run's odds: month-by-month totals with plain-sentence notes, the game-by-game path, whose guess is closest, and how common the total is among the run's simulations.

### `seasons_of_the_day.json`

Append-only history: date, season, run, total and closest guess for every published season of the day. Comparing these with the model's distribution shows the daily draws aren't cherry-picked.

### `backtest.json`

The model's score projecting past seasons of top home run hitters from before Opening Day: log score, 50% and 90% range coverage, median error and a PIT histogram, for the tuning seasons and the held-out ones, plus every player-season's projected range and actual total.

### `events.json`

Append-only list of things worth announcing: home runs, multi-homer games, records passed, lead changes in the bet. Each event has an `id` that only increases.

## Rules

- **Every file carries `"schema": <n>`.** A consumer that sees a schema number it doesn't know stops and logs, rather than guessing.
- **Publishing is atomic:** write the run folder first, then `events.json`, then `latest.json` last. A reader following `latest.json` never sees a half-written run.
- **Run folders are immutable.** Their paths are unique, so they can be cached forever.
- **Events are delivered at least once.** Consumers keep a cursor (`last_event_id` they've handled), save it only after acting, and skip ids they've already handled.
- **Changing the contract:** edit the schema here first, bump `schema` for anything that isn't backwards compatible, then update the model, then the consumers.

## Folders

- `schema/`: JSON Schema (draft 2020-12) for each file.
- `examples/`: example files that should validate against the schemas.
