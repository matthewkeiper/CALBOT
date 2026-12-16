"""Write outputs in the contract layout, atomically: run folder, then events.json and
seasons_of_the_day.json, then latest.json last.

Each file is written to a temp name and renamed into place, so a reader never sees a half-written file.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import __version__

SCHEMA = 1


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def merge_events(existing: dict | None, new: list[dict]) -> dict:
    """Append events whose key isn't published yet. Existing events are never changed or renumbered."""
    existing = existing or {"schema": SCHEMA, "last_event_id": 0, "events": []}
    if existing.get("schema") != SCHEMA:
        raise ValueError(f"events.json has schema {existing.get('schema')}, expected {SCHEMA}")
    seen = {e["key"] for e in existing["events"]}
    events = list(existing["events"])
    last = existing["last_event_id"]
    for e in new:
        if e["key"] in seen:
            continue
        last += 1
        events.append({"id": last, **e})
        seen.add(e["key"])
    return {"schema": SCHEMA, "last_event_id": last, "events": events}


def merge_days(existing: dict | None, sotd: dict) -> dict:
    """Append this date's season unless the date is already published. Published days never change."""
    existing = existing or {"schema": SCHEMA, "days": []}
    if existing.get("schema") != SCHEMA:
        raise ValueError(f"seasons_of_the_day.json has schema {existing.get('schema')}, expected {SCHEMA}")
    if any(d["date"] == sotd["date"] for d in existing["days"]):
        return existing
    day = {k: sotd[k] for k in ("date", "season", "run_id", "total", "closest")}
    return {"schema": SCHEMA, "days": sorted(existing["days"] + [day], key=lambda d: d["date"])}


def _seasons(out_dir: Path) -> dict:
    """Per-season pointers from the current latest.json. Outputs published before latest.json
    had `seasons` get one entry, for the season of the run it points to."""
    path = out_dir / "latest.json"
    if not path.exists():
        return {}
    latest = json.loads(path.read_text(encoding="utf-8"))
    if "seasons" in latest:
        return dict(latest["seasons"])
    odds = out_dir / "runs" / latest["run_id"] / "odds.json"
    if not odds.exists():
        return {}
    season = json.loads(odds.read_text(encoding="utf-8"))["season"]
    return {str(season): {"run_id": latest["run_id"], "updated_at": latest["updated_at"]}}


def publish(out_dir: Path, result: dict, now: datetime | None = None) -> dict:
    out_dir = Path(out_dir)
    run_id = result["odds"]["run_id"]
    run_dir = out_dir / "runs" / run_id
    if run_dir.exists():
        raise FileExistsError(f"run folder {run_dir} already exists; run folders are immutable")

    # 1. The run folder.
    for name in ("odds", "distribution", "season_log", "season_of_the_day"):
        if name in result:
            _write(run_dir / f"{name}.json", result[name])

    # 2. events.json (append-only).
    events_path = out_dir / "events.json"
    existing = json.loads(events_path.read_text(encoding="utf-8")) if events_path.exists() else None
    events = merge_events(existing, result["events"])
    _write(events_path, events)

    # 2b. seasons_of_the_day.json (append-only, one entry per date).
    sotd = result.get("season_of_the_day")
    if sotd:
        days_path = out_dir / "seasons_of_the_day.json"
        existing = json.loads(days_path.read_text(encoding="utf-8")) if days_path.exists() else None
        _write(days_path, merge_days(existing, sotd))

    # 3. latest.json, last.
    now = now or datetime.now(timezone.utc)
    updated = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    seasons = _seasons(out_dir)
    entry = {"run_id": run_id, "updated_at": updated}
    if sotd:
        entry["season_of_the_day"] = sotd["date"]
    seasons[str(result["odds"]["season"])] = entry
    latest = {
        "schema": SCHEMA,
        "run_id": run_id,
        "last_event_id": events["last_event_id"],
        "model_version": __version__,
        "updated_at": updated,
        "seasons": dict(sorted(seasons.items())),
    }
    _write(out_dir / "latest.json", latest)
    return latest
