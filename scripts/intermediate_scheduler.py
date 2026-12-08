#!/usr/bin/env python3
"""Recense et sélectionne les courses intermédiaires du jour."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from hyperion.history import API_BASE, fetch_json
from hyperion.intermediate_schedule import (
    build_schedule,
    render_schedule_messages,
    render_status_message,
    select_due,
)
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
    done.update(key.strip() for key in args.skip_keys.split(",") if key.strip())
    now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    selected = select_due(rows, now, done, lead_minutes=args.lead_minutes)
    print(json.dumps(selected or {}, ensure_ascii=False))
    return 0


def _deliver(subject: str, messages: list[str]) -> int:
    from hyperion.config import Settings
    from hyperion.delivery import Delivery

    settings = Settings()
    reports = Delivery(settings).deliver(subject=subject, messages=messages)
    for report in reports:
        print(f"[{report.channel}] {report.ok} — {report.detail}", file=sys.stderr)
    failures = [
        report for report in reports
        if report.channel in {"telegram", "email"} and not report.ok
    ]
    if not settings.dry_run and failures:
        detail = " ; ".join(f"{report.channel}: {report.detail}" for report in failures)
        print(
            f"::warning::Livraison partiellement ou totalement échouée — {detail}. "
            "Le rapport reste conservé dans le run GitHub et le workflow continue.",
            file=sys.stderr,
        )
    # Une livraison est secondaire : le rapport généré doit rester disponible
    # dans les artefacts/logs et dans le dépôt même si un canal est indisponible.
    return 0


def report(args: argparse.Namespace) -> int:
    schedule = json.loads(Path(args.schedule).read_text(encoding="utf-8"))
    return _deliver(
        f"MEGASUS — recensement des courses du {schedule.get('date', 'jour')}",
        render_schedule_messages(schedule),
    )


def status_report(args: argparse.Namespace) -> int:
    selected = json.loads(Path(args.selected).read_text(encoding="utf-8"))
    return _deliver(
        f"MEGASUS — planificateur intermédiaire du {args.date}",
        [render_status_message(args.date, selected or None)],
    )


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
    s.add_argument(
        "--skip-keys",
        default="",
        help="clés séparées par des virgules à ignorer pour ce passage uniquement",
    )
    s.set_defaults(func=select)
    r = sub.add_parser("report", help="envoyer le recensement quotidien")
    r.add_argument("--schedule", required=True)
    r.set_defaults(func=report)
    sr = sub.add_parser("status-report", help="envoyer l'état d'un passage intermédiaire")
    sr.add_argument("--date", required=True)
    sr.add_argument("--selected", required=True, help="JSON sélectionné, ou {} si aucune course")
    sr.set_defaults(func=status_report)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
