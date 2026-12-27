import datetime as dt
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("tm", Path(__file__).parents[1] / "scripts/tendance_matin.py")
tm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tm)


def test_selection_des_courses(tmp_path):
    date = dt.date(2026, 12, 27)
    now = dt.datetime(2026, 12, 27, 6, tzinfo=dt.timezone.utc)
    course = lambda n, h: {"meeting": 1, "course": n, "start_time": f"2026-12-27T{h}:00:00+00:00"}
    dossier = tmp_path / "data/runs/2026/12/27"
    dossier.mkdir(parents=True)
    (dossier / "20261227-x-r1c3.json").write_text("{}")
    choisies = tm.a_analyser([course(1, "07"), course(2, "12"), course(3, "13")], date, now, tmp_path)
    assert [c["course"] for c in choisies] == [2]


def test_resume_sans_cotes_utilise_le_classement(tmp_path):
    dossier = tmp_path / "data/runs/2026/12/27"
    dossier.mkdir(parents=True)
    (dossier / "20261227-x-r1c2.json").write_text(
        '{"provisoire": true, "decision": {"status": "indisponible"}, "classement": [{"numero": 4}, {"numero": 6}]}'
    )
    assert tm.resume(dt.date(2026, 12, 27), tmp_path) == ["R1C2  : 4-6 (sans cotes, indicatif)"]


def test_course_sans_cotes_est_refaite(tmp_path):
    dossier = tmp_path / "data/runs/2099/01/01"
    dossier.mkdir(parents=True)
    fichier = dossier / "20990101-x-r1c1.json"
    course = {"meeting": 1, "course": 1, "start_time": "2099-01-01T15:00:00+00:00"}
    maintenant = dt.datetime(2099, 1, 1, 6, tzinfo=dt.timezone.utc)
    refaire = lambda: list(tm.a_analyser([course], dt.date(2099, 1, 1), maintenant, tmp_path))
    fichier.write_text('{"provisoire": true}')
    assert refaire() == [course]
    fichier.write_text('{"provisoire": true, "decision": {"selection": [{"numero": 1}]}}')
    assert refaire() == []
    fichier.write_text('{"decision": {}}')
    assert refaire() == []
