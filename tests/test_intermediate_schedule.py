from __future__ import annotations

import datetime as dt
import json

from hyperion.intermediate_schedule import (
    build_schedule,
    render_schedule_messages,
    render_status_message,
    select_due,
)
from scripts.orchestration_guard import due_course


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


def test_select_due_retourne_la_prochaine_course_et_ignore_les_cles_deja_auto():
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


def test_select_due_rattrape_une_course_dont_le_depart_est_passe():
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    now = dt.datetime(2026, 12, 7, 10, 30, tzinfo=dt.timezone.utc)
    selected = select_due(rows, now, set(), lead_minutes=90)
    assert selected["race"] == "R2C1"


def test_render_schedule_indique_depart_lancement_optimal_et_decoupage():
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    messages = render_schedule_messages(
        {"date": "2026-12-07", "courses": rows}, max_chars=260
    )
    assert len(messages) > 1
    whole = "\n".join(messages)
    assert "R2C1" in whole
    assert "départ 10:00 UTC" in whole
    assert "lancement optimal 08:30 UTC" in whole
    assert "RÉFÉRENCE EXCLUE" in whole
    assert all(len(message) <= 260 for message in messages)


def test_render_status_signale_absence_de_course_due():
    message = render_status_message("2026-12-07", None)
    assert "Aucune course restante n'est due ou à rattraper" in message
    assert "départ − 90 min" in message


def test_orchestration_guard_detecte_une_course_due(tmp_path):
    schedule = tmp_path / "schedule.json"
    state = tmp_path / "state.json"
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    schedule.write_text(json.dumps({"date": "2026-12-07", "courses": rows}))
    state.write_text(json.dumps({"completed": []}))

    selected = due_course(
        schedule,
        state,
        dt.datetime(2026, 12, 7, 8, 35, tzinfo=dt.timezone.utc),
    )

    assert selected["automatic_key"] == "2026-12-07:R2C1"


def test_orchestration_guard_ignore_les_courses_deja_terminees(tmp_path):
    schedule = tmp_path / "schedule.json"
    state = tmp_path / "state.json"
    rows = build_schedule(payload(), dt.date(2026, 12, 7))
    schedule.write_text(json.dumps({"date": "2026-12-07", "courses": rows}))
    state.write_text(json.dumps({"completed": ["2026-12-07:R2C1", "2026-12-07:R2C2"]}))

    selected = due_course(
        schedule,
        state,
        dt.datetime(2026, 12, 7, 8, 35, tzinfo=dt.timezone.utc),
    )

    assert selected is None
