import datetime as dt

import pytest

from hyperion.ingestion import IngestionError
from hyperion.models import Discipline
from hyperion.pmu_race import parse_race_reference, select_requested_race
from hyperion.pmu_auto import race_from_pmu


def course(number=3):
    return {
        "numOrdre": number,
        "libelle": "PRIX DE PARIS",
        "heureDepart": 1796302500000,
        "distance": 2100,
        "montantPrix": 68000,
        "specialite": "TROT_ATTELE",
        "conditions": "Course attelée de test",
        "paris": [],
    }


def programme():
    return {"programme": {"reunions": [{
        "numOfficiel": 1,
        "hippodrome": {"libelleCourt": "VINCENNES"},
        "courses": [course(1), course(3)],
    }]}}


def test_parse_race_reference_is_strict():
    assert parse_race_reference(" r1c3 ") == (1, 3)
    with pytest.raises(IngestionError, match="R1C3"):
        parse_race_reference("R1C")


def test_select_requested_race_uses_exact_meeting_and_course():
    selected = select_requested_race(programme(), "R1C3")
    assert selected.meeting == 1
    assert selected.race_number == 3
    assert selected.hippodrome == "VINCENNES"


def test_select_requested_race_refuses_missing_reference():
    with pytest.raises(IngestionError, match="R2C3.*introuvable"):
        select_requested_race(programme(), "R2C3")


def test_manual_race_metadata_is_not_labeled_as_burkina_quinte():
    payload = {"participants": [{"nom": "CHEVAL TEST", "numPmu": 4}]}
    candidate = select_requested_race(programme(), "R1C3")
    race = race_from_pmu(
        dt.date(2026, 12, 4), candidate, payload,
        programme_url="https://example.test/programme",
        course=course(3), operator="PMU officiel (course choisie)",
        country="France", bet_type=None,
    )
    assert race.meta.operator == "PMU officiel (course choisie)"
    assert race.meta.country == "France"
    assert race.meta.bet_type is None
    assert race.meta.discipline is Discipline.TROT_ATTELE
    assert race.race_id.endswith("-r1c3")
