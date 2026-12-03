import datetime as dt

import pytest

from hyperion.ingestion import IngestionError
from hyperion.models import Discipline
from hyperion.pmu_auto import race_from_pmu, select_reference_race
from hyperion.pmu import enrich_race


def course(number=1, pari_type="QUINTE_PLUS", audience="NATIONAL"):
    return {
        "numOrdre": number,
        "libelle": "PRIX DE TEST",
        "heureDepart": 1796302500000,
        "distance": 2100,
        "montantPrix": 68000,
        "specialite": "TROT_ATTELE",
        "conditions": "Course attelée de test",
        "paris": [{"typePari": pari_type, "audience": audience, "enVente": True}],
    }


def programme(*courses):
    return {
        "programme": {
            "reunions": [{
                "numOfficiel": 1,
                "hippodrome": {"libelleCourt": "VINCENNES"},
                "courses": list(courses),
            }]
        }
    }


def test_select_reference_race_requires_official_marker():
    selected = select_reference_race(programme(course()))
    assert (selected.meeting, selected.race_number) == (1, 1)
    assert "QUINTE_PLUS" in selected.reason


def test_select_reference_race_accepts_closed_historical_pool():
    historical = course()
    historical["paris"][0]["enVente"] = False
    selected = select_reference_race(programme(historical))
    assert selected.race_number == 1


def test_select_reference_race_refuses_ambiguous_programme():
    with pytest.raises(IngestionError, match="ambiguë"):
        select_reference_race(programme(course(1), course(2)))


def test_select_reference_race_refuses_non_national_quinte():
    with pytest.raises(IngestionError, match="aucune course"):
        select_reference_race(programme(course(audience="REGIONAL")))


def test_race_from_pmu_keeps_official_fields_and_does_not_invent_data():
    target = dt.date(2026, 12, 3)
    payload = {
        "participants": [
            {
                "nom": "CHEVAL TEST",
                "numPmu": 4,
                "statut": "PARTANT",
                "driver": "D. TEST",
                "entraineur": "E. TEST",
                "age": 7,
                "sexe": "HONGRE",
                "musique": "1a2a3a",
                "nombreCourses": 20,
                "nombreVictoires": 4,
                "nombrePlaces": 9,
                "gainsParticipant": {"gainsCarriere": 1250000},
                "dernierRapportDirect": {"rapport": 4.5, "dateRapport": 1796300000000},
                "dernierRapportReference": {"rapport": 5.0, "dateRapport": 1796200000000},
            }
        ]
    }
    race = race_from_pmu(
        target,
        select_reference_race(programme(course())),
        payload,
        programme_url="https://online.turfinfo.api.pmu.fr/rest/client/7/programme/03122026",
        course=course(),
    )
    race, report = enrich_race(race, payload)
    assert report.matched == 1
    assert race.meta.date == target
    assert race.meta.hippodrome == "VINCENNES"
    assert race.meta.discipline is Discipline.TROT_ATTELE
    assert race.meta.source_url.endswith("/03122026")
    assert race.horses[0].name == "CHEVAL TEST"
    assert race.horses[0].number == 4
    assert race.horses[0].driver == "D. TEST"
    assert race.horses[0].odds_latest == 4.5
    assert race.horses[0].odds_pdf == 5.0
    assert race.horses[0].gains == 12500.0
    assert race.horses[0].raw["pmu_auto"]["nom"] == "CHEVAL TEST"
