#!/usr/bin/env python3
"""Recense et sélectionne les courses intermédiaires du jour."""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from hyperion.history import API_BASE, fetch_json
from hyperion.intermediate_schedule import build_schedule, select_due
from hyperion.storage import JsonStore


def _date(raw: str | None) -> dt.date:
    return dt.date.fromisoformat(raw) if raw else dt.datetime.now(dt.timezone.utc).date()


def build(args: argparse.Namespace) -> int:
    import requests
    date = _date(args.date)
    session = requests.Session()
    payload = fetch_json(f"{API_BASE}/{date:%d%m%Y}", session, 30.0, 2)
    rows = build_schedule(payload, date)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"schema_version": "1.0", "date": date.isoformat(), "courses": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(rows)} courses recensées dans {out}")
    return 0


def select(args: argparse.Namespace) -> int:
    date = _date(args.date)
    payload = json.loads(Path(args.schedule).read_text(encoding="utf-8"))
    rows = payload.get("courses") or []
    done = {
        str(record.get("automatic_key"))
        for record in JsonStore().records_for(date)
        if record.get("execution_mode") == "automatic_intermediate" and record.get("automatic_key")
    }
    if args.state and Path(args.state).exists():
        state = json.loads(Path(args.state).read_text(encoding="utf-8"))
        done.update(str(key) for key in state.get("completed", []))
    now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    selected = select_due(rows, now, done, lead_minutes=args.lead_minutes)
    print(json.dumps(selected or {}, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--date")
    b.add_argument("--out", required=True)
    b.set_defaults(func=build)
    s = sub.add_parser("select")
    s.add_argument("--date")
    s.add_argument("--schedule", required=True)
    s.add_argument("--now")
    s.add_argument("--lead-minutes", type=int, default=90)
    s.add_argument("--state", help="état JSON des clés automatiques déjà traitées")
    s.set_defaults(func=select)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
