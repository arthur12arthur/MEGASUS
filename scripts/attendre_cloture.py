"""Attend l'heure optimale avant de lancer l'analyse : DÉPART - HYPERION_LEAD_MIN minutes.

Les cotes sont d'autant plus justes qu'on est proche du départ. L'heure du départ de la
course Quinté du jour (France) est lue dans le programme PMU. En cas de DOUTE (programme
illisible, pas de Quinté) : on lance IMMÉDIATEMENT, jamais d'échec.

MAIS si le départ du Quinté est déjà PASSÉ, l'analyse est REFUSÉE (code de sortie 2) :
cotes closes, résultat déjà connu — cas du 24/11 -> 01/12/2026, où des crons GitHub
retardés jusqu'après le départ produisaient des analyses « apres_course » hors bilans.

Deux modes via HYPERION_ATTENTE_MODE :
  - "attente" (défaut) : attendre DÉPART - HYPERION_LEAD_MIN min (plafond
    HYPERION_MAX_WAIT_MIN), puis lancer — créneaux du matin ;
  - "verif" : ne pas attendre, seulement vérifier que le départ n'est pas passé —
    créneaux de rattrapage tardifs, où passer avant le départ compte plus que la
    fraîcheur des cotes.

HYPERION_ANALYSE_APRES_DEPART=1 : déverrouillage explicite — analyse immédiate même
après le départ (cas échéant volontaire et tracé).
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hyperion.history import API_BASE, fetch_json  # noqa: E402


def quinte_start(programme: dict) -> dt.datetime | None:
    prog = programme.get("programme", programme)
    starts = []
    for reunion in prog.get("reunions", []):
        if (reunion.get("pays") or {}).get("code") != "FRA":
            continue
        for course in reunion.get("courses", []):
            paris = {str(p.get("codePari")) for p in (course.get("paris") or [])}
            if any("QUINTE" in code for code in paris) and course.get("heureDepart"):
                starts.append(dt.datetime.fromtimestamp(course["heureDepart"] / 1000, dt.timezone.utc))
    return min(starts) if starts else None


def record_start(
    now: dt.datetime,
    root: Path | None = None,
    target_date: dt.date | None = None,
) -> dt.datetime | None:
    """Départ de la course réellement analysée à la date cible, sinon None.

    Le Quinté PMU n'est pas toujours la course du journal LONAB (ex. 04/12/2026 : Vincennes
    nocturne à 19h15 UTC alors que le Quinté part vers 12h55). Quand une analyse (tendance)
    existe déjà pour la date cible, c'est SON heure de départ qui commande l'attente.
    """
    import json

    target_date = target_date or now.date()
    base = (root or Path(__file__).resolve().parent.parent) / "data" / "runs" / f"{target_date:%Y}" / f"{target_date:%m}" / f"{target_date:%d}"
    starts = []
    for path in sorted(base.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))["meta"]["start_time"]
            moment = dt.datetime.fromisoformat(raw)
        except Exception:
            continue
        if moment.tzinfo is not None and not json.loads(path.read_text(encoding="utf-8")).get("apres_course"):
            starts.append(moment)
    return min(starts) if starts else None


def wait_seconds(now: dt.datetime, start: dt.datetime | None, lead_min: int = 90, cap_min: int = 330) -> float:
    """Secondes à attendre (0 si l'heure est passée ou inconnue ; plafonné à cap_min)."""
    if start is None:
        return 0.0
    target = start - dt.timedelta(minutes=lead_min)
    return max(0.0, min((target - now).total_seconds(), cap_min * 60.0))


def after_depart(now: dt.datetime, start: dt.datetime | None) -> bool:
    """True si le départ est déjà passé (l'instant exact du départ compris)."""
    return start is not None and now >= start


def force_apres_depart() -> bool:
    """True si HYPERION_ANALYSE_APRES_DEPART vaut 1/true/oui/yes."""
    return os.environ.get("HYPERION_ANALYSE_APRES_DEPART", "").strip().lower() in {"1", "true", "oui", "yes"}


def main() -> int:
    lead = int(os.environ.get("HYPERION_LEAD_MIN", "90"))
    cap = int(os.environ.get("HYPERION_MAX_WAIT_MIN", "330"))
    mode = os.environ.get("HYPERION_ATTENTE_MODE", "attente").strip().lower()
    now = dt.datetime.now(dt.timezone.utc)
    raw_target_date = os.environ.get("HYPERION_TARGET_DATE", "").strip()
    if raw_target_date:
        try:
            target_date = dt.date.fromisoformat(raw_target_date)
        except ValueError:
            print(f"Date cible invalide : {raw_target_date} (format attendu AAAA-MM-JJ)")
            return 2
    else:
        target_date = now.date()
    try:
        import requests

        session = requests.Session()
        session.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
        start = record_start(now, target_date=target_date)
        if start is None:
            programme = fetch_json(f"{API_BASE}/{target_date:%d%m%Y}", session, 30.0, 3)
            start = quinte_start(programme)
    except Exception as exc:
        print(f"Programme PMU illisible ({exc}) : lancement immédiat.")
        return 0
    if start is None:
        print("Pas de Quinté français trouvé : lancement immédiat.")
        return 0
    if after_depart(now, start):
        if not force_apres_depart():
            print(
                f"La course analysée est partie à {start:%H:%M} UTC (il est {now:%H:%M} UTC) : analyse refusée "
                "après le départ — cotes closes, course déjà connue. Relancez un créneau avant le "
                "départ, ou forcez avec HYPERION_ANALYSE_APRES_DEPART=1."
            )
            return 2
        print("Départ déjà passé mais HYPERION_ANALYSE_APRES_DEPART=1 : analyse forcée après le départ.")
    if mode == "verif":
        print(f"Départ de la course : {start:%H:%M} UTC ; il est {now:%H:%M} UTC : analyse autorisée, sans attente.")
        return 0
    secs = wait_seconds(now, start, lead, cap)
    print(f"Départ de la course : {start:%H:%M} UTC ; lancement visé : {start - dt.timedelta(minutes=lead):%H:%M} UTC ; attente {secs / 60:.0f} min.")
    end = time.monotonic() + secs
    while (left := end - time.monotonic()) > 0:
        time.sleep(min(left, 600))
        print(f"  … encore {max(0, end - time.monotonic()) / 60:.0f} min", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
