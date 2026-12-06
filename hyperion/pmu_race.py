"""Fournisseur PMU pour l'analyse manuelle d'une course précise.

Ce module est séparé de ``PmuAutoProvider`` : il ne cherche pas la course
nationale et ne modifie pas le chemin LONAB. La sélection est volontairement
explicite (date + notation RnCm) afin d'éviter toute confusion de programme.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import replace
from typing import Any, Mapping

from hyperion.ingestion import IngestionError
from hyperion.pmu import API_BASE, PmuUnavailable, enrich_race, fetch_participants, participants_url
from hyperion.pmu_auto import PmuRaceCandidate, race_from_pmu
from hyperion.models import Race
from hyperion import relay

_RACE_REF = re.compile(r"^R(?P<meeting>\d+)C(?P<course>\d+)$", re.IGNORECASE)


def parse_race_reference(value: str) -> tuple[int, int]:
    """Parse une référence stricte ``R1C3`` et refuse les formes incomplètes."""
    match = _RACE_REF.fullmatch(value.strip())
    if not match:
        raise IngestionError("référence invalide : utilisez le format R1C3 (réunion et course obligatoires)")
    return int(match.group("meeting")), int(match.group("course"))


def select_requested_race(payload: Mapping[str, Any], reference: str) -> PmuRaceCandidate:
    """Sélectionne exactement RnCm dans le programme PMU fourni."""
    meeting_wanted, course_wanted = parse_race_reference(reference)
    programme = payload.get("programme", payload)
    candidates: list[PmuRaceCandidate] = []
    for reunion in programme.get("reunions", []):
        if not isinstance(reunion, Mapping) or reunion.get("numOfficiel") != meeting_wanted:
            continue
        hippo = reunion.get("hippodrome") or {}
        hippodrome = hippo.get("libelleCourt") or hippo.get("libelleLong") or ""
        for course in reunion.get("courses", []):
            if not isinstance(course, Mapping) or course.get("numOrdre") != course_wanted:
                continue
            candidates.append(PmuRaceCandidate(
                meeting=meeting_wanted,
                race_number=course_wanted,
                hippodrome=str(hippodrome),
                name=str(course.get("libelle") or ""),
                reason=f"référence explicite {reference.upper()} dans le programme PMU officiel",
                course=course,
            ))
    if not candidates:
        raise IngestionError(f"course {reference.upper()} introuvable dans le programme PMU de la date demandée")
    if len(candidates) != 1:
        raise IngestionError(f"référence {reference.upper()} ambiguë dans le programme PMU")
    return candidates[0]


class PmuRaceProvider:
    """Construit une course Hyperion depuis une date et une référence RnCm."""

    def __init__(self, timeout_s: float = 20.0, max_retries: int = 2, session: Any = None) -> None:
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        if session is None:
            import requests
            session = requests.Session()
        self.session = session

    def fetch(self, date: dt.date | None, reference: str) -> Race:
        target = date or dt.date.today()
        # Contrôle local avant le réseau : une faute de saisie ne doit pas
        # déclencher une requête PMU ni être masquée par une panne réseau.
        parse_race_reference(reference)
        programme_url = f"{API_BASE}/{target:%d%m%Y}"
        try:
            from hyperion.history import fetch_json
            programme = fetch_json(programme_url, self.session, self.timeout_s, self.max_retries)
            candidate = select_requested_race(programme, reference)
            payload = fetch_participants(
                participants_url(target, candidate.meeting, candidate.race_number),
                self.session, self.timeout_s, self.max_retries,
            )
            race = race_from_pmu(
                target, candidate, payload, programme_url=programme_url,
                course=candidate.course, operator="PMU officiel (course choisie)",
                country="France", bet_type=relay.game_from_course(candidate.course),
            )
            enriched, report = enrich_race(race, payload)
            if report.matched == 0:
                raise IngestionError("réponse PMU sans partants exploitables pour la course choisie")
            return enriched
        except (PmuUnavailable, IngestionError):
            raise
        except Exception as exc:
            raise IngestionError(f"recherche de la course {reference.upper()} impossible : {exc}") from exc


__all__ = ["PmuRaceProvider", "parse_race_reference", "select_requested_race"]
