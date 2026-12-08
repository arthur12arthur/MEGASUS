"""Détecte une course intermédiaire due pour réveiller son workflow."""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

from hyperion.intermediate_schedule import select_due


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def due_course(schedule_path: Path, state_path: Path, now: dt.datetime | None = None) -> dict[str, Any] | None:
    """Retourne la prochaine course due, ou None si le tableau n'est pas prêt."""
    schedule = load_json(schedule_path, {})
    rows = schedule.get("courses") if isinstance(schedule, dict) else None
    if not isinstance(rows, list):
        return None
    state = load_json(state_path, {})
    completed = state.get("completed", []) if isinstance(state, dict) else []
    done = {str(key) for key in completed} if isinstance(completed, list) else set()
    current = now or dt.datetime.now(dt.timezone.utc)
    return select_due(rows, current, done, lead_minutes=90)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--date", required=True)
    args = parser.parse_args()

    selected = due_course(args.schedule, args.state)
    result = {
        "date": args.date,
        "due": bool(selected),
        "course": selected,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
