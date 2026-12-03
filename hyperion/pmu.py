"""Enrichissement des partants à partir de l'API publique PMU (``participants``).

Principes
---------
* Les champs du PDF LONAB ne sont JAMAIS écrasés : on ne comble que ce qui manque.
* Les champs de RÉSULTAT (``ordreArrivee``, ``commentaireApresCourse``) ne
  sont jamais lus par :func:`enrich_race` : aucune fuite d'information vers le
  score. Ils servent uniquement à l'évaluation, via :func:`extract_results`.
* La cote « direct » alimente ``odds_latest`` (MarketWatch) ; la cote de
  référence est conservée dans ``raw['pmu']`` avec son horodatage.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping

from hyperion.models import Horse, Race
from hyperion.music import parse_music

API_BASE = "https://online.turfinfo.api.pmu.fr/rest/client/7/programme"


class PmuUnavailable(RuntimeError):
    """L'API PMU n'a pas répondu de façon exploitable (réseau, format, blocage)."""


_GENERIC_NAMES = {
    "attele", "monte", "plat", "haies", "steeple", "steeple chase", "cross", "cross country",
    "obstacle", "obstacles", "trot", "galop", "course", "",
}


def _hippo_key(text: str | None) -> str:
    """Clé de comparaison d'hippodrome : « PARIS-VINCENNES » ~ « VINCENNES »."""
    key = _norm(text).replace("paris ", "").replace(" ", "")
    return key


def resolve_race(
    programme: Mapping[str, Any],
    hippodrome: str | None,
    race_number: int | None,
    name: str | None = None,
) -> tuple[int, int] | None:
    """Retrouve (réunion, course) PMU à partir des métadonnées disponibles.

    Le chemin normal utilise l'hippodrome et le n° de course. Pour les anciens
    journaux LONAB, l'hippodrome peut être absent ou pollué par un extrait du
    nom du prix : dans ce cas, le n° et le nom servent de repli. Le repli refuse
    toute égalité ambiguë afin de ne jamais mélanger deux courses.
    """
    if not race_number:
        return None
    prog = programme.get("programme", programme)
    found: list[tuple[int, int, str]] = []
    for reunion in prog.get("reunions", []):
        h = reunion.get("hippodrome") or {}
        keys = {_hippo_key(h.get("libelleCourt")), _hippo_key(h.get("libelleLong"))}
        target = _hippo_key(hippodrome)
        if target and not any(k and (k == target or k in target or target in k) for k in keys):
            continue
        for course in reunion.get("courses", []):
            if course.get("numOrdre") == race_number:
                found.append((reunion["numOfficiel"], race_number, course.get("libelle") or ""))
    if not found:
        return None

    target_name = _norm(name)
    name_in_hippodrome = bool(hippodrome and target_name and target_name in _norm(hippodrome))
    label_in_hippodrome = bool(
        hippodrome and len(found) == 1 and found[0][2] and _norm(found[0][2]) in _norm(hippodrome)
    )
    generic = not target_name or target_name in _GENERIC_NAMES or name_in_hippodrome or label_in_hippodrome
    if not hippodrome and len(found) > 1 and (generic or not target_name):
        return None
    if target_name and not generic:
        def score(label: str) -> tuple[int, int]:
            wanted = set(target_name.split())
            actual = set(_norm(label).split())
            overlap = len(wanted & actual)
            return overlap, len(actual)

        scored = [(score(row[2]), row) for row in found]
        best_score = max(item[0] for item in scored)
        best = [row for item_score, row in scored if item_score == best_score]
        # Un nom court ou très bruité ne suffit pas à départager deux réunions.
        if best_score[0] < 2 and not any(
            target_name in _norm(row[2]) or _norm(row[2]) in target_name for row in found
        ):
            return None
        if len(best) != 1:
            return None
        found = best
    if len(found) != 1:
        return None
    reunion_no, course_no, label = found[0]
    if target_name and not generic:
        a, b = target_name, _norm(label)
        # Le journal LONAB colle parfois le prix à l'hippodrome et peut ajouter
        # une phrase issue du commentaire : un recouvrement de mots suffit ici,
        # mais un conflit complet reste refusé.
        wanted, actual = set(a.split()), set(b.split())
        if not (a in b or b in a or wanted & actual):
            return None
    return reunion_no, course_no


def participants_url(date: dt.date, meeting: int, race_number: int) -> str:
    """URL de l'endpoint ``participants`` (à valider en ligne : non testé ici)."""
    return f"{API_BASE}/{date:%d%m%Y}/R{meeting}/C{race_number}/participants"


@dataclass
class EnrichmentReport:
    matched: int = 0
    unmatched_pmu: list[str] = field(default_factory=list)
    unmatched_race: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "matched": self.matched,
            "unmatched_pmu": list(self.unmatched_pmu),
            "unmatched_race": list(self.unmatched_race),
            "warnings": list(self.warnings),
        }


def _norm(text: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()


def names_match(pdf_name: str | None, pmu_name: str | None) -> bool:
    """Même cheval malgré un nom du PDF « pollué » par le driver/propriétaire.

    « NOLITO G.GUEDJ-GAY » (PDF) et « NOLITO » (PMU) désignent le même cheval : on accepte
    quand l'un des noms normalisés commence par l'autre, à une frontière de mot.
    """
    a, b = _norm(pdf_name), _norm(pmu_name)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 3 and long_.startswith(short + " ")


def _iso(ms: Any) -> str | None:
    try:
        return dt.datetime.fromtimestamp(float(ms) / 1000.0, dt.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _rate(block: Mapping[str, Any] | None) -> float | None:
    value = (block or {}).get("rapport")
    return float(value) if isinstance(value, (int, float)) and value > 1.0 else None


def load_payload(source: Path | str | Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(source, Mapping):
        return source
    return json.loads(Path(source).read_text(encoding="utf-8"))


def extract_results(payload: Mapping[str, Any]) -> dict[int, int]:
    """Ordre d'arrivée {numéro: rang} — réservé à l'ÉVALUATION, jamais au score."""
    out: dict[int, int] = {}
    for item in payload.get("participants", []):
        rank, number = item.get("ordreArrivee"), item.get("numPmu")
        if isinstance(rank, int) and rank > 0 and isinstance(number, int):
            out[number] = rank
    return out


def _enriched(horse: Horse, item: Mapping[str, Any]) -> Horse:
    music = parse_music(item.get("musique"))
    direct = _rate(item.get("dernierRapportDirect"))
    reference = _rate(item.get("dernierRapportReference"))
    gains = (item.get("gainsParticipant") or {}).get("gainsCarriere")
    weight = item.get("handicapPoids")
    changes: dict[str, Any] = {}

    def fill(attr: str, value: Any) -> None:
        if value in (None, "", ()):
            return
        if getattr(horse, attr) in (None, "", ()):
            changes[attr] = value

    fill("driver", (item.get("driver") or "").strip() or None)
    fill("trainer", (item.get("entraineur") or "").strip() or None)
    fill("age", item.get("age") if isinstance(item.get("age"), int) else None)
    fill("sex", item.get("sexe"))
    fill("gains", gains / 100.0 if isinstance(gains, (int, float)) else None)  # centimes -> €
    fill("runs", item.get("nombreCourses"))
    fill("wins", item.get("nombreVictoires"))
    fill("places", item.get("nombrePlaces"))
    fill("recent_places", music.places)
    fill("music", item.get("musique"))
    fill("weight_kg", weight / 10.0 if isinstance(weight, (int, float)) and weight > 0 else None)
    fill("odds_pdf", reference)  # cote de référence PMU seulement si le PDF n'en a pas

    if direct is not None:
        changes["odds_latest"] = direct
    if str(item.get("statut", "PARTANT")).upper() != "PARTANT":
        changes["non_runner"] = True

    pmu_name = (item.get("nom") or "").strip()
    if pmu_name and _norm(pmu_name) != _norm(horse.name):
        changes["name"] = pmu_name  # nom canonique PMU (le PDF y colle parfois le driver)

    raw = dict(horse.raw)
    raw["pmu"] = {
        "odds_direct": direct,
        "odds_direct_at": _iso((item.get("dernierRapportDirect") or {}).get("dateRapport")),
        "odds_reference": reference,
        "odds_reference_at": _iso((item.get("dernierRapportReference") or {}).get("dateRapport")),
        "draw": item.get("placeCorde"),
        "driver_change": item.get("driverChange"),
        "blinkers": item.get("oeilleres"),
        "music_incidents": music.incidents,
        "statut": item.get("statut"),
    }
    changes["raw"] = raw
    return replace(horse, **changes)


def enrich_race(race: Race, payload: Mapping[str, Any]) -> tuple[Race, EnrichmentReport]:
    """Retourne une NOUVELLE course enrichie + un rapport (la course d'origine est intacte)."""
    report = EnrichmentReport()
    if extract_results(payload):
        report.warnings.append(
            "résultats d'arrivée présents : la course est déjà courue, les cotes "
            "« direct » sont les cotes finales (analyse a posteriori, pas une prévision)"
        )
    by_number = {p.get("numPmu"): p for p in payload.get("participants", [])}
    seen: set[Any] = set()
    horses: list[Horse] = []
    for horse in race.horses:
        item = by_number.get(horse.number)
        if item is None:
            report.unmatched_race.append(horse.name)
            horses.append(horse)
            continue
        if not names_match(horse.name, item.get("nom")):
            report.warnings.append(
                f"n°{horse.number} : nom PDF « {horse.name} » ≠ nom PMU « {item.get('nom')} » — ignoré"
            )
            report.unmatched_race.append(horse.name)
            horses.append(horse)
            continue
        seen.add(horse.number)
        report.matched += 1
        horses.append(_enriched(horse, item))
    report.unmatched_pmu = [
        str(p.get("nom")) for n, p in by_number.items() if n not in seen
    ]
    return replace(race, horses=horses), report


def _session() -> Any:
    import requests

    return requests.Session()


def fetch_participants(
    url: str, session: Any = None, timeout_s: float = 20.0, max_retries: int = 2
) -> Mapping[str, Any]:
    """Télécharge le JSON ``participants`` ; lève :class:`PmuUnavailable` sinon."""
    if session is None:
        import requests

        session = requests.Session()
    last: Exception | None = None
    for _ in range(max(1, max_retries)):
        try:
            response = session.get(url, timeout=timeout_s, headers={"Accept": "application/json"})
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, Mapping) or not payload.get("participants"):
                raise PmuUnavailable("réponse sans liste « participants »")
            return payload
        except PmuUnavailable as exc:
            last = exc
        except Exception as exc:  # réseau, HTTP, JSON : jamais bloquant pour l'appelant
            last = exc
    raise PmuUnavailable(f"{url} : {last}")


def enrich_from_pmu(
    race: Race,
    payload: Mapping[str, Any] | None = None,
    *,
    session: Any = None,
    timeout_s: float = 20.0,
    max_retries: int = 2,
) -> tuple[Race, dict[str, Any]]:
    """Enrichit la course sans JAMAIS lever d'exception : au pire, la course d'origine
    est rendue telle quelle avec un statut explicite (tracé dans le rapport)."""
    try:
        resolved_by = None
        if payload is None:
            meeting = re.sub(r"\D", "", race.meta.meeting or "")
            number = race.meta.race_number
            if race.meta.date is None or not number:
                return race, {
                    "status": "ignore",
                    "reason": "date ou numéro de course inconnus : appel PMU impossible",
                }
            if meeting:
                reunion, resolved_by = int(meeting), "pdf"
            else:
                from hyperion.history import fetch_json

                programme = fetch_json(f"{API_BASE}/{race.meta.date:%d%m%Y}", session or _session(), timeout_s, max_retries)
                found = resolve_race(programme, race.meta.hippodrome, number, race.meta.name)
                if found is None:
                    return race, {
                        "status": "ignore",
                        "reason": "course introuvable ou ambiguë dans le programme PMU "
                        f"({race.meta.hippodrome} C{number}) : aucun enrichissement",
                    }
                reunion, _ = found
                resolved_by = "programme_pmu"
            url = participants_url(race.meta.date, reunion, int(number))
            payload = fetch_participants(url, session, timeout_s, max_retries)
        enriched, report = enrich_race(race, payload)
    except PmuUnavailable as exc:
        return race, {"status": "indisponible", "reason": str(exc)}
    except Exception as exc:  # garde-fou ultime : l'analyse continue sans enrichissement
        return race, {"status": "erreur", "reason": f"{type(exc).__name__}: {exc}"}
    if report.matched == 0:
        return race, {"status": "aucun_apparie", **report.as_dict()}
    return enriched, {"status": "ok", "resolu_par": resolved_by, **report.as_dict()}


__all__ = [
    "EnrichmentReport",
    "PmuUnavailable",
    "enrich_from_pmu",
    "fetch_participants",
    "enrich_race",
    "extract_results",
    "resolve_race",
    "load_payload",
    "participants_url",
]
