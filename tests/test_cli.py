"""Tests de l'interface en ligne de commande."""

from __future__ import annotations

import datetime as dt
import json

import pytest

from hyperion.cli import main
from hyperion.synthetic import SyntheticProvider


class TestDemo:
    def test_demo_texte(self, capsys):
        assert main(["demo", "--seed", "3", "--index", "2"]) == 0
        out = capsys.readouterr().out
        assert "Hyperion" in out or "HYPERION" in out
        assert "Classement" in out

    def test_demo_json(self, capsys):
        assert main(["demo", "--seed", "3", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["classement"]
        assert "_verite_latente" in payload


class TestRun:
    def test_run_depuis_json(self, tmp_path, capsys):
        provider = SyntheticProvider(seed=5)
        synthetic = provider.race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
        assert main(["run", "--input", str(journal), "--panel", str(panel)]) == 0
        assert "Classement" in capsys.readouterr().out

    def test_run_json(self, tmp_path, capsys):
        provider = SyntheticProvider(seed=5)
        synthetic = provider.race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
        assert main(["run", "--input", str(journal), "--panel", str(panel), "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["consensusinterne"]["ranking"]

    def test_run_avec_panel_et_cotes(self, tmp_path, capsys):
        provider = SyntheticProvider(seed=6)
        synthetic = provider.race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        ordered = synthetic.race.order_by_odds()
        panel.write_text(
            json.dumps({"Genybet": [h.name for h in ordered[:5]]}), encoding="utf-8"
        )
        odds = tmp_path / "odds.json"
        odds.write_text(json.dumps(synthetic.market_odds), encoding="utf-8")
        assert main(["run", "--input", str(journal), "--panel", str(panel), "--odds", str(odds)]) == 0
        assert "panel" in capsys.readouterr().out

    def test_run_auto_consulte_le_provider_externe(self, monkeypatch, capsys):
        from hyperion.external import ManualPanelProvider
        from hyperion import lonab_auto

        synthetic = SyntheticProvider(seed=8).race(dt.date.today(), 1)
        monkeypatch.setattr(lonab_auto.LonabAutoProvider, "fetch", lambda self, d=None: synthetic.race)
        monkeypatch.setenv(
            "HYPERION_EXTERNAL_URLS",
            json.dumps({"Genybet": "https://example.test/{date}"}),
        )

        def fake_fetch(self, race, panel, as_of=None):
            return ManualPanelProvider({"Genybet": [h.name for h in race.order_by_odds()[:10]]}).fetch(race)

        monkeypatch.setattr("hyperion.external.HttpPanelProvider.fetch", fake_fetch)
        assert main(["run", "--auto", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["externalconsensus"]["panel_consulted"] == ["Genybet"]

    def test_run_stocke_le_rapport(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path / "runs"))
        # Le test ne doit pas dépendre de l'heure à laquelle il tourne : la course synthétique
        # a un départ fixe, et la règle « course déjà partie » refuse de stocker passé cette heure.
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: False)
        provider = SyntheticProvider(seed=7)
        synthetic = provider.race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
        assert main(["run", "--input", str(journal), "--panel", str(panel), "--store"]) == 0
        assert "stocké" in capsys.readouterr().err
        assert list((tmp_path / "runs").rglob("*.json")), "le rapport doit aller dans HYPERION_RUNS_DIR"

    def test_analyse_apres_depart_enregistree_avec_avertissement(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path / "runs"))
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: True)
        synthetic = SyntheticProvider(seed=7).race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
        assert main(["run", "--input", str(journal), "--panel", str(panel), "--store"]) == 0
        files = list((tmp_path / "runs").rglob("*.json"))
        assert files, "l'analyse tardive doit être enregistrée"
        record = json.loads(files[0].read_text(encoding="utf-8"))
        assert record["apres_course"] is True and "APRÈS LE DÉPART" in record["avertissement"]

    def test_analyse_tardive_n_ecrase_pas_l_avant_course(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path / "runs"))
        synthetic = SyntheticProvider(seed=7).race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: False)
        assert main(["run", "--input", str(journal), "--panel", str(panel), "--store"]) == 0
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: True)
        assert main(["run", "--input", str(journal), "--panel", str(panel), "--store"]) == 0
        files = list((tmp_path / "runs").rglob("*.json"))
        assert len(files) == 1
        assert not json.loads(files[0].read_text(encoding="utf-8")).get("apres_course")

    def test_deux_analyses_avant_course_ne_remplacent_pas_le_pronostic(
        self, tmp_path, capsys, monkeypatch
    ):
        """Deux `run --store` avant-course : un seul fichier, premier contenu conservé."""
        monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path / "runs"))
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: False)
        synthetic = SyntheticProvider(seed=7).race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
        args = ["run", "--input", str(journal), "--panel", str(panel), "--store"]
        assert main(args) == 0
        files = list((tmp_path / "runs").rglob("*.json"))
        assert len(files) == 1
        premier_contenu = files[0].read_text(encoding="utf-8")
        # Un second passage avant-course ne doit jamais écraser le pronostic stocké.
        assert main(args) == 0
        files = list((tmp_path / "runs").rglob("*.json"))
        assert len(files) == 1, "le pronostic d'avant-course ne doit pas être écrasé"
        assert files[0].read_text(encoding="utf-8") == premier_contenu
        assert "déjà stocké" in capsys.readouterr().err

    def test_analyse_manuelle_forcee_remplace_un_rapport_existant(
        self, tmp_path, capsys, monkeypatch
    ):
        """Un workflow manuel explicite peut relancer la même course à volonté."""
        monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path / "runs"))
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: False)
        synthetic = SyntheticProvider(seed=7).race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")
        args = ["run", "--input", str(journal), "--panel", str(panel), "--store"]
        assert main(args) == 0
        assert main([*args, "--force"]) == 0
        assert "déjà stocké" not in capsys.readouterr().err

    def test_panel_video_aucun_appel_reseau_aucune_attente(self, tmp_path, capsys, monkeypatch):
        """Garde-fou réseau : `run --panel {}` ne tente AUCUN appel HTTP et ne
        dort jamais — tous les tests de ce fichier tournent hors réseau."""
        import time

        import requests

        def _interdit(*args, **kwargs):
            raise AssertionError("accès réseau tenté dans un test")

        def _sommeil(_secondes):
            raise AssertionError("attente de réseau dans un test")

        monkeypatch.setattr(requests, "get", _interdit)
        monkeypatch.setattr(requests, "post", _interdit)
        monkeypatch.setattr(time, "sleep", _sommeil)
        synthetic = SyntheticProvider(seed=5).race(dt.date.today(), 1)
        journal = tmp_path / "journal.json"
        journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")
        assert main(["run", "--input", str(journal), "--panel", str(panel)]) == 0
        assert "Classement" in capsys.readouterr().out

    # --- Règle « tendance du matin » puis pronostic final -------------------------------

    def _lancer(self, tmp_path, monkeypatch, *, tendance, tardif=False):
        monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path / "runs"))
        monkeypatch.setattr("hyperion.cli.after_departure", lambda *a, **k: tardif)
        monkeypatch.setattr("hyperion.cli.is_tendance", lambda *a, **k: tendance)
        journal = tmp_path / "journal.json"
        if not journal.exists():
            synthetic = SyntheticProvider(seed=7).race(dt.date.today(), 1)
            journal.write_text(json.dumps(synthetic.race.as_dict()), encoding="utf-8")
        panel = tmp_path / "panel.json"
        panel.write_text("{}", encoding="utf-8")  # aucun accès réseau
        code = main(["run", "--input", str(journal), "--panel", str(panel), "--store"])
        assert code == 0
        files = list((tmp_path / "runs").rglob("*.json"))
        return [json.loads(f.read_text(encoding="utf-8")) for f in files]

    def test_analyse_tot_marquee_tendance(self, tmp_path, monkeypatch):
        (rec,) = self._lancer(tmp_path, monkeypatch, tendance=True)
        assert rec["provisoire"] is True and "TENDANCE" in rec["avertissement"]

    def test_final_remplace_la_tendance(self, tmp_path, monkeypatch):
        self._lancer(tmp_path, monkeypatch, tendance=True)
        (rec,) = self._lancer(tmp_path, monkeypatch, tendance=False)
        assert not rec.get("provisoire") and rec["remplace_tendance"] is True

    def test_tendance_n_ecrase_ni_tendance_ni_final(self, tmp_path, monkeypatch):
        self._lancer(tmp_path, monkeypatch, tendance=False)
        (rec,) = self._lancer(tmp_path, monkeypatch, tendance=True)
        assert not rec.get("provisoire"), "un final existant n'est jamais remplacé par une tendance"

    def test_analyse_tardive_conserve_la_tendance(self, tmp_path, monkeypatch):
        self._lancer(tmp_path, monkeypatch, tendance=True)
        (rec,) = self._lancer(tmp_path, monkeypatch, tendance=False, tardif=True)
        assert rec["provisoire"] is True and not rec.get("apres_course")

    def test_fenetre_du_final(self):
        from types import SimpleNamespace

        from hyperion.cli import is_tendance

        now = dt.datetime(2026, 12, 4, 6, 0, tzinfo=dt.timezone.utc)
        depart = lambda h, m: SimpleNamespace(start_time=dt.datetime(2026, 12, 4, h, m, tzinfo=dt.timezone.utc))
        assert is_tendance(depart(12, 55), now)  # 6 h 55 avant : tendance
        assert not is_tendance(depart(7, 30), now)  # 1 h 30 avant : final
        assert not is_tendance(SimpleNamespace(start_time=None), now)  # inconnu : final

    def test_date_invalide(self):
        from hyperion.cli import _parse_date

        with pytest.raises(SystemExit) as exc:
            _parse_date("pas-une-date")
        assert "invalide" in str(exc.value)

    def test_date_valide(self):
        from hyperion.cli import _parse_date

        assert _parse_date("2026-09-20") == dt.date(2026, 9, 20)
        assert _parse_date(None) is None


class TestBacktestCli:
    def test_backtest_court(self, capsys):
        assert main(["backtest", "--n", "4", "--seed", "1"]) == 0
        out = capsys.readouterr().out
        assert "Top 5" in out

    def test_backtest_json(self, capsys):
        assert main(["backtest", "--n", "3", "--seed", "1", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["summary"]["n"] == 3
        assert len(payload["runs"]) == 3


class TestCalibrateCli:
    def test_calibrate_court(self, capsys):
        assert main(["calibrate", "--n", "3", "--seed", "1"]) == 0
        out = capsys.readouterr().out
        assert "concentration" in out
        assert "retenue" in out

    def test_calibrate_json(self, capsys):
        assert main(["calibrate", "--n", "3", "--seed", "1", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert "best" in payload
        assert "scores" in payload


class TestEvaluateCli:
    def test_evaluate_sans_historique(self, capsys):
        assert main(["evaluate"]) == 0
        out = capsys.readouterr().out
        assert "Courses évaluées" in out

    def test_evaluate_json(self, capsys):
        assert main(["evaluate", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert "races" in payload
