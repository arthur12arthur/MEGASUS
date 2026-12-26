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
        # Courses françaises seulement (la course nationale est toujours gardée).
        etrangere = (reunion.get("pays") or {}).get("code") not in (None, "FRA")
        hippo = reunion.get("hippodrome") or {}
        hippodrome = str(hippo.get("libelleCourt") or hippo.get("libelleLong") or "")
        for course in reunion.get("courses", []):
            if not isinstance(course, Mapping) or not isinstance(course.get("numOrdre"), int):
                continue
            if etrangere and not _is_reference(course):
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
    """Sélectionne la prochaine course due, y compris une course en retard.

    Le planificateur doit pouvoir rattraper un déclenchement GitHub retardé :
    une course dont la fenêtre ``départ - 90 min`` est dépassée reste donc
    sélectionnable tant qu'elle n'est pas enregistrée comme traitée.
    """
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
        if target <= now:
            due.append(row)
    return min(due, key=lambda row: row["start_time"]) if due else None


def _display_time(value: str) -> str:
    try:
        return dt.datetime.fromisoformat(value).strftime("%H:%M UTC")
    except (TypeError, ValueError):
        return "heure inconnue"


def render_schedule_messages(
    schedule: Mapping[str, Any],
    *,
    max_chars: int = 3800,
) -> list[str]:
    """Rend le recensement quotidien en messages courts compatibles Telegram."""
    date = str(schedule.get("date") or "date inconnue")
    rows = [dict(row) for row in schedule.get("courses") or []]
    if not rows:
        return [
            f"🏇 MEGASUS — Recensement quotidien\nDate : {date}\n\n"
            "Aucune course PMU exploitable n'a été recensée."
        ]

    lines = [
        "🏇 MEGASUS — Recensement quotidien",
        f"Date : {date} · {len(rows)} course(s) recensée(s)",
        "Heures en UTC · lancement automatique prévu à départ − 90 min",
        "La course nationale de référence est exclue des courses intermédiaires.",
        "",
    ]
    for row in rows:
        start = str(row.get("start_time") or "")
        try:
            optimal = dt.datetime.fromisoformat(start) - dt.timedelta(minutes=90)
            optimal_text = optimal.strftime("%H:%M UTC")
        except (TypeError, ValueError):
            optimal_text = "inconnue"
        marker = " · RÉFÉRENCE EXCLUE" if row.get("is_reference") else ""
        lines.append(
            f"{row.get('race', '?')} · {row.get('hippodrome') or 'hippodrome inconnu'}"
            f" · départ {_display_time(start)} · lancement optimal {optimal_text}{marker}"
        )

    messages: list[str] = []
    current = lines[:5]
    for line in lines[5:]:
        candidate = "\n".join(current + [line])
        if len(candidate) > max_chars and len(current) >= 5:
            messages.append("\n".join(current))
            current = [
                f"🏇 MEGASUS — Recensement quotidien (suite) · {date}",
                "Heures en UTC · lancement automatique prévu à départ − 90 min",
                "",
                line,
            ]
        else:
            current.append(line)
    if current:
        messages.append("\n".join(current))
    return messages


def render_status_message(date: str, selected: Mapping[str, Any] | None) -> str:
    """Rend l'état d'un passage, y compris quand aucune course n'est due."""
    if selected:
        return (
            "🏇 MEGASUS — Course intermédiaire retenue\n"
            f"Date : {date}\n"
            f"Course : {selected.get('race', 'inconnue')} · "
            f"{selected.get('hippodrome') or 'hippodrome inconnu'}\n"
            f"Départ : {_display_time(str(selected.get('start_time') or ''))}\n"
            "Fenêtre de lancement : départ − 90 min\n"
            "Le rapport détaillé de cette analyse est envoyé séparément."
        )
    return (
        "🏇 MEGASUS — Passage du planificateur intermédiaire\n"
        f"Date : {date}\n\n"
        "Aucune course restante n'est due ou à rattraper "
        "(lancement prévu à départ − 90 min). Le prochain passage vérifiera à nouveau."
    )


__all__ = ["build_schedule", "select_due", "render_schedule_messages", "render_status_message"]
