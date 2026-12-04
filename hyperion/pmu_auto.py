"""Fournisseur de secours : course de référence PMU trouvée par date.

Ce module est volontairement indépendant de ``LonabAutoProvider``. Il ne modifie
pas le chemin LONAB existant : il exploite uniquement le programme officiel PMU
et exige un marqueur explicite ``QUINTE_PLUS`` / ``NATIONAL``.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Mapping

from hyperion.analysis.discipline import detect_discipline
from hyperion.ingestion import IngestionError, _slug
from hyperion.models import Horse, Race, RaceMeta
from hyperion.pmu import (
    API_BASE,
    PmuUnavailable,
    enrich_race,
    fetch_participants,
    participants_url,
)


@dataclass(frozen=True)
class PmuRaceCandidate:
    """Course PMU retenue et justification de la sélection."""

    meeting: int
    race_number: int
    hippodrome: str
    name: str
    reason: str
    course: Mapping[str, Any]


class PmuAutoProvider:
    """Construit une course Hyperion depuis le programme PMU officiel du jour.

    La sélection ne suppose pas que tous les pays ouest-africains partagent
    toujours la même course : elle vérifie le marqueur de pari national et refuse
    les réponses absentes ou ambiguës.
    """

    def __init__(self, timeout_s: float = 20.0, max_retries: int = 2, session: Any = None) -> None:
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        if session is None:
            import requests

            session = requests.Session()
        self.session = session

    def fetch(self, date: dt.date | None = None) -> Race:
        target = date or dt.date.today()
        programme_url = f"{API_BASE}/{target:%d%m%Y}"
        try:
            from hyperion.history import fetch_json

            programme = fetch_json(
                programme_url,
                self.session,
                self.timeout_s,
                self.max_retries,
            )
            candidate = select_reference_race(programme)
            payload = fetch_participants(
                participants_url(target, candidate.meeting, candidate.race_number),
                self.session,
                self.timeout_s,
                self.max_retries,
            )
            race = race_from_pmu(
                target,
                candidate,
                payload,
                programme_url=programme_url,
                course=candidate.course,
            )
        except (PmuUnavailable, IngestionError):
            raise
        except Exception as exc:
            raise IngestionError(f"recherche PMU automatique impossible : {exc}") from exc

        enriched, report = enrich_race(race, payload)
        if report.matched == 0:
            raise IngestionError("réponse PMU sans partants exploitables")
        return enriched


def _programme(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("programme", payload)
    if not isinstance(value, Mapping):
        raise IngestionError("réponse du programme PMU mal formée")
    return value


def _is_reference(course: Mapping[str, Any]) -> bool:
    return any(
        str(pari.get("typePari", "")).upper() == "QUINTE_PLUS"
        and str(pari.get("audience", "")).upper() == "NATIONAL"
        for pari in course.get("paris", [])
        if isinstance(pari, Mapping)
    )


def select_reference_race(payload: Mapping[str, Any]) -> PmuRaceCandidate:
    """Sélectionne la course marquée QUINTE_PLUS/NATIONAL, sans heuristique silencieuse."""
    candidates: list[PmuRaceCandidate] = []
    for reunion in _programme(payload).get("reunions", []):
        if not isinstance(reunion, Mapping):
            continue
        meeting = reunion.get("numOfficiel")
        hippodrome = (reunion.get("hippodrome") or {}).get("libelleCourt")
        for course in reunion.get("courses", []):
            if not isinstance(course, Mapping) or not _is_reference(course):
                continue
            if not isinstance(meeting, int) or not isinstance(course.get("numOrdre"), int):
                continue
            candidates.append(
                PmuRaceCandidate(
                    meeting=meeting,
                    race_number=course["numOrdre"],
                    hippodrome=str(hippodrome or ""),
                    name=str(course.get("libelle") or ""),
                    reason="pari QUINTE_PLUS avec audience NATIONAL dans le programme PMU officiel",
                    course=course,
                )
            )
    if not candidates:
        raise IngestionError(
            "aucune course PMU marquée QUINTE_PLUS/NATIONAL pour la date demandée"
        )
    if len(candidates) != 1:
        labels = ", ".join(
            f"R{c.meeting}C{c.race_number} {c.hippodrome} — {c.name}" for c in candidates
        )
        raise IngestionError(f"sélection PMU ambiguë ({len(candidates)} candidates) : {labels}")
    return candidates[0]


def _timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, (int, float)):
        return None
    try:
        return dt.datetime.fromtimestamp(value / 1000.0, dt.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _horse_seed(item: Mapping[str, Any]) -> Horse:
    name = str(item.get("nom") or "").strip()
    number = item.get("numPmu")
    if not name or not isinstance(number, int):
        raise IngestionError("partant PMU sans nom ou numéro exploitable")
    return Horse(
        horse_id=_slug(name),
        name=name,
        number=number,
        raw={"pmu_auto": dict(item)},
    )


def race_from_pmu(
    date: dt.date,
    candidate: PmuRaceCandidate,
    participants_payload: Mapping[str, Any],
    *,
    programme_url: str,
    course: Mapping[str, Any] | None = None,
    operator: str = "PMU'B (secours PMU officiel)",
    country: str = "Burkina Faso",
    bet_type: str | None = "QUINTE_PLUS",
) -> Race:
    """Construit une Race à partir du JSON participants, sans inventer de champ."""
    participants = participants_payload.get("participants")
    if not isinstance(participants, list) or not participants:
        raise IngestionError("réponse participants PMU vide")
    horses = [_horse_seed(item) for item in participants if isinstance(item, Mapping)]
    if not horses:
        raise IngestionError("aucun partant PMU valide")
    # Le programme complet n'est pas nécessaire pour le modèle canonique : les
    # champs absents restent None et seront affichés comme données manquantes.
    course = course if isinstance(course, Mapping) else {}
    specialite = course.get("specialite") or course.get("discipline")
    discipline, _ = detect_discipline(specialite, str(course.get("conditions") or ""))
    start = _timestamp(course.get("heureDepart"))
    meta = RaceMeta(
        operator=operator,
        country=country,
        race_country="France",
        meeting=f"R{candidate.meeting}",
        hippodrome=candidate.hippodrome or None,
        date=date,
        start_time=start,
        race_number=candidate.race_number,
        name=candidate.name or None,
        distance_m=course.get("distance") if isinstance(course.get("distance"), int) else None,
        prize=float(course["montantPrix"]) if isinstance(course.get("montantPrix"), (int, float)) else None,
        discipline=discipline,
        race_type=str(specialite) if specialite else None,
        source_url=programme_url,
        bet_type=bet_type,
    )
    race_id = f"{date:%Y%m%d}-{_slug(candidate.hippodrome or 'inconnu')}-r{candidate.meeting}c{candidate.race_number}"
    race = Race(meta=meta, horses=horses, race_id=race_id)
    return race


__all__ = [
    "PmuAutoProvider",
    "PmuRaceCandidate",
    "race_from_pmu",
    "select_reference_race",
]
