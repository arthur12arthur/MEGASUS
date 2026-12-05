"""Attente avant le départ du Quinté : calcul pur, jamais bloquant en cas de doute."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json

import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("attendre", ROOT / "scripts" / "attendre_cloture.py")
attendre = importlib.util.module_from_spec(spec)
spec.loader.exec_module(attendre)

PROGRAMME = json.loads((ROOT / "tests" / "fixtures" / "pmu_programme_20261017_trim.json").read_text(encoding="utf-8"))
UTC = dt.timezone.utc


def test_depart_du_quinte_lu_dans_le_programme():
    start = attendre.quinte_start(PROGRAMME)
    assert start is not None and start.tzinfo is not None and start.date() == dt.date(2026, 10, 17)


def test_attente_jusqu_a_depart_moins_90_minutes():
    start = dt.datetime(2026, 10, 17, 13, 0, tzinfo=UTC)
    now = dt.datetime(2026, 10, 17, 8, 30, tzinfo=UTC)
    assert attendre.wait_seconds(now, start, 90) == 3 * 3600  # cible 11h30 -> 3 h


def test_pas_d_attente_si_l_heure_est_passee_ou_inconnue():
    start = dt.datetime(2026, 10, 17, 13, 0, tzinfo=UTC)
    assert attendre.wait_seconds(dt.datetime(2026, 10, 17, 12, 0, tzinfo=UTC), start, 90) == 0
    assert attendre.wait_seconds(dt.datetime(2026, 10, 17, 8, 0, tzinfo=UTC), None) == 0


def test_attente_plafonnee():
    start = dt.datetime(2026, 10, 17, 20, 0, tzinfo=UTC)
    now = dt.datetime(2026, 10, 17, 6, 0, tzinfo=UTC)
    assert attendre.wait_seconds(now, start, 90, cap_min=330) == 330 * 60


def test_depart_deja_pass():
    start = dt.datetime(2026, 10, 17, 13, 0, tzinfo=UTC)
    assert attendre.after_depart(dt.datetime(2026, 10, 17, 13, 0, tzinfo=UTC), start)  # à l'heure exacte : parti
    assert attendre.after_depart(dt.datetime(2026, 10, 17, 13, 1, tzinfo=UTC), start)
    assert not attendre.after_depart(dt.datetime(2026, 10, 17, 12, 59, tzinfo=UTC), start)
    assert not attendre.after_depart(dt.datetime(2026, 10, 17, 8, 0, tzinfo=UTC), None)


def _programme_avec_depart(heure_depart: dt.datetime) -> dict:
    """Programme minimal (forme PMU reale) avec un seul Quinté français à l'heure donnée."""
    return {
        "reunions": [
            {
                "pays": {"code": "FRA"},
                "courses": [{"paris": [{"codePari": "QUINTE+"}], "heureDepart": int(heure_depart.timestamp() * 1000)}],
            }
        ]
    }


def _pmu_factice(monkeypatch, programme):
    monkeypatch.setattr(attendre, "fetch_json", lambda url, session, timeout_s=30.0, retries=3: programme)


def test_main_refuse_apres_depart(monkeypatch, capsys):
    # La fixture est datee du 17/10/2026 : son Quinte est toujours parti au moment des tests.
    _pmu_factice(monkeypatch, PROGRAMME)
    monkeypatch.setenv("HYPERION_ATTENTE_MODE", "verif")
    monkeypatch.delenv("HYPERION_ANALYSE_APRES_DEPART", raising=False)
    assert attendre.main() == 2
    assert "refusée" in capsys.readouterr().out


def test_main_force_apres_depart(monkeypatch, capsys):
    _pmu_factice(monkeypatch, PROGRAMME)
    monkeypatch.setenv("HYPERION_ATTENTE_MODE", "verif")
    monkeypatch.setenv("HYPERION_ANALYSE_APRES_DEPART", "1")
    assert attendre.main() == 0
    assert "forcée" in capsys.readouterr().out


def test_main_verif_sans_attente_avant_depart(monkeypatch, capsys):
    _pmu_factice(monkeypatch, _programme_avec_depart(dt.datetime.now(UTC) + dt.timedelta(hours=6)))
    monkeypatch.setenv("HYPERION_ATTENTE_MODE", "verif")
    monkeypatch.delenv("HYPERION_ANALYSE_APRES_DEPART", raising=False)
    assert attendre.main() == 0
    assert "autorisée, sans attente" in capsys.readouterr().out


def test_main_programme_illisible_lance_quand_meme(monkeypatch, capsys):
    # Invariant conserve : un DOUTE (panne, programme illisible) ne bloque jamais l'analyse.
    def boom(url, session, timeout_s=30.0, retries=3):
        raise OSError("panne reseau")

    monkeypatch.setattr(attendre, "fetch_json", boom)
    monkeypatch.setenv("HYPERION_ATTENTE_MODE", "verif")
    monkeypatch.delenv("HYPERION_ANALYSE_APRES_DEPART", raising=False)
    assert attendre.main() == 0
    assert "illisible" in capsys.readouterr().out


_REAL_RECORD_START = attendre.record_start


@pytest.fixture(autouse=True)
def _sans_enregistrement_du_jour(monkeypatch):
    """Les tests de main() ne doivent pas lire les vrais enregistrements du dépôt."""
    monkeypatch.setattr(attendre, "record_start", lambda *a, **k: None)


def test_record_start_prefere_la_course_analysee(tmp_path):
    now = dt.datetime(2026, 12, 4, 7, 0, tzinfo=dt.timezone.utc)
    folder = tmp_path / "data" / "runs" / "2026" / "12" / "04"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text(json.dumps({"meta": {"start_time": "2026-12-04T19:15:00+00:00"}}), encoding="utf-8")
    (folder / "b.json").write_text(json.dumps({"meta": {"start_time": "2026-12-04T12:55:00+00:00"}, "apres_course": True}), encoding="utf-8")
    assert _REAL_RECORD_START(now, tmp_path) == dt.datetime(2026, 12, 4, 19, 15, tzinfo=dt.timezone.utc)
    assert _REAL_RECORD_START(dt.datetime(2026, 12, 5, 7, 0, tzinfo=dt.timezone.utc), tmp_path) is None


def test_record_start_utilise_la_date_cible(tmp_path):
    now = dt.datetime(2026, 12, 5, 21, 0, tzinfo=UTC)
    folder = tmp_path / "data" / "runs" / "2026" / "12" / "06"
    folder.mkdir(parents=True)
    (folder / "demain.json").write_text(
        json.dumps({"meta": {"start_time": "2026-12-06T10:53:00+00:00"}}),
        encoding="utf-8",
    )
    assert _REAL_RECORD_START(now, tmp_path, dt.date(2026, 12, 6)) == dt.datetime(
        2026, 12, 6, 10, 53, tzinfo=UTC
    )
