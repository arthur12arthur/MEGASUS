from __future__ import annotations

import datetime as dt

from hyperion.intermediate_schedule import build_schedule, select_due


def stamp(hour: int, minute: int) -> int:
    return int(dt.datetime(2026, 12, 7, hour, minute, tzinfo=dt.timezone.utc).timestamp() * 1000)


def payload() -> dict:
    return {"programme": {"reunions": [{
        "numOfficiel": 2,
        "hippodrome": {"libelleCourt": "Lyon"},
        "courses": [
            {"numOrdre": 1, "heureDepart": stamp(10, 0), "libelle": "Course 1", "paris": []},
            {"numOrdre": 2, "heureDepart": stamp(10, 5), "libelle": "Course 2", "paris": []},
            {"numOrdre": 3, "heureDepart": stamp(11, 0), "libelle": "Quinte", "paris": [{"typePari": "QUINTE_PLUS", "audience": "NATIONAL"}]},
        ],
    }]}}


def test_build_schedule_recense_et_exclut_la_reference_nationale():
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    assert [row["race"] for row in rows] == ["R2C1", "R2C2", "R2C3"]
    assert rows[0]["is_reference"] is False
    assert rows[2]["is_reference"] is True
    assert rows[0]["automatic_key"] == "2026-12-07:R2C1"


def test_select_due_ne_retourne_qu_une_course_et_ignore_les_cles_deja_auto():
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    now = dt.datetime(2026, 12, 7, 8, 35, tzinfo=dt.timezone.utc)
    selected = select_due(rows, now, set(), lead_minutes=90)
    assert selected["race"] == "R2C1"
    selected = select_due(rows, now, {"2026-12-07:R2C1"}, lead_minutes=90)
    assert selected["race"] == "R2C2"


def test_un_lancement_manuel_n_est_pas_une_cle_automatique():
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    now = dt.datetime(2026, 12, 7, 8, 35, tzinfo=dt.timezone.utc)
    # Le workflow manuel ne renseigne pas execution_mode/automatic_key :
    # le planificateur ne peut donc pas le confondre avec une génération automatique.
    done = {"2026-12-07:R2C1"}
    selected = select_due(rows, now, done, lead_minutes=90)
    assert selected["race"] == "R2C2"
