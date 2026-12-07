"""Planification déterministe des courses intermédiaires du programme PMU."""
from __future__ import annotations

import datetime as dt
from typing import Any, Mapping, Sequence


def _programme(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("programme", payload)
    return value if isinstance(value, Mapping) else {}


def _is_reference(course: Mapping[str, Any]) -> bool:
    return any(
        str(pari.get("typePari", "")).upper() == "QUINTE_PLUS"
        and str(pari.get("audience", "")).upper() == "NATIONAL"
        for pari in course.get("paris", [])
        if isinstance(pari, Mapping)
    )


def _start(value: Any) -> dt.datetime | None:
    if not isinstance(value, (int, float)):
        return None
    try:
        return dt.datetime.fromtimestamp(value / 1000.0, dt.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def build_schedule(payload: Mapping[str, Any], date: dt.date) -> list[dict[str, Any]]:
    """Normalise toutes les courses dont l’heure officielle est exploitable."""
    rows: list[dict[str, Any]] = []
    for reunion in _programme(payload).get("reunions", []):
        if not isinstance(reunion, Mapping) or not isinstance(reunion.get("numOfficiel"), int):
            continue
        meeting = int(reunion["numOfficiel"])
        hippo = reunion.get("hippodrome") or {}
        hippodrome = str(hippo.get("libelleCourt") or hippo.get("libelleLong") or "")
        for course in reunion.get("courses", []):
            if not isinstance(course, Mapping) or not isinstance(course.get("numOrdre"), int):
                continue
            start = _start(course.get("heureDepart"))
            if start is None or start.date() != date:
                continue
            number = int(course["numOrdre"])
            reference = f"R{meeting}C{number}"
            rows.append({
                "date": date.isoformat(), "race": reference,
                "meeting": meeting, "course": number,
                "hippodrome": hippodrome,
                "name": str(course.get("libelle") or ""),
                "start_time": start.isoformat(),
                "automatic_key": f"{date.isoformat()}:{reference}",
                "is_reference": _is_reference(course),
            })
    return sorted(rows, key=lambda row: (row["start_time"], row["race"]))


def select_due(
    schedule: Sequence[Mapping[str, Any]],
    now: dt.datetime,
    done_keys: set[str],
    lead_minutes: int = 90,
) -> dict[str, Any] | None:
    """Sélectionne une seule course intermédiaire due, jamais déjà automatique."""
    due: list[dict[str, Any]] = []
    for raw in schedule:
        row = dict(raw)
        if row.get("is_reference") or row.get("automatic_key") in done_keys:
            continue
        try:
            start = dt.datetime.fromisoformat(str(row["start_time"]))
        except (KeyError, TypeError, ValueError):
            continue
        target = start - dt.timedelta(minutes=lead_minutes)
        if target <= now < start:
            due.append(row)
    return min(due, key=lambda row: row["start_time"]) if due else None


__all__ = ["build_schedule", "select_due"]
