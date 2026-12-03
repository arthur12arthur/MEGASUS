"""Évaluation du soir : arrivée officielle PMU -> bilan -> cumul prédit/observé."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from hyperion.evaluation import results as ev

FIX = Path(__file__).parent / "fixtures"
PROGRAMME = json.loads((FIX / "pmu_programme_20261017_trim.json").read_text(encoding="utf-8"))
COURSE3 = next(c for c in PROGRAMME["programme"]["reunions"][0]["courses"] if c["numOrdre"] == 3)
ARRIVEE = [int(n) for g in COURSE3["ordreArrivee"] for n in g]


class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class _Session:
    def __init__(self):
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        return _Resp(PROGRAMME)


def _record(selection=(1, 2, 3, 4, 5), ranking=None):
    nums = list(range(1, 12))
    return {
        "kind": "analysis", "race_id": "20261017-auteuil-c3", "date": "2026-10-17",
        "meta": {"hippodrome": "AUTEUIL", "race_number": 3, "name": COURSE3["libelle"], "date": "2026-10-17"},
        "marketwatch": {"signals": [{"horse_id": f"c{n}", "number": n, "odds_latest": 2.0 + n} for n in nums]},
        "classement": [{"horse_id": f"c{n}", "numero": n} for n in (ranking or nums)],
        "decision": {"classe": "ouverte", "nb_attendu_dans_top5": 2.4, "p_gagnant_dans_selection": 0.6,
                     "p_au_moins": {"3": 0.45},
                     "selection": [{"numero": n} for n in selection],
                     "criteres": [{"respecte": False}]},
    }


def test_arrivee_officielle_lue_dans_le_programme():
    session = _Session()
    out = ev.fetch_official_results([_record()], session, log=lambda m: None)
    got = out["20261017-auteuil-c3"]
    assert got["numbers"] == ARRIVEE and got["result"].winner == f"c{ARRIVEE[0]}"
    assert session.calls[0].endswith("/programme/17102026")


def test_course_inconnue_ou_non_terminee_est_ignoree():
    rec = _record()
    rec["meta"]["hippodrome"] = "CHANTILLY"
    assert ev.fetch_official_results([rec], _Session(), log=lambda m: None) == {}


def test_bilan_compare_selection_systeme_et_favori():
    rec = _record(selection=tuple(ARRIVEE[:3]) + (98, 99), ranking=ARRIVEE + [99])
    bilan = ev.evaluate_record(rec, {"numbers": ARRIVEE})
    assert bilan["bons_dans_top5"] == 3 and bilan["gagnant_dans_selection"] is True
    assert bilan["au_moins_3_reel"] is True and bilan["systeme_gagnant_en_tete"] is True
    assert bilan["favori_marche"] == 1 and bilan["criteres_respectes"] is False


def test_cumul_compare_predit_et_observe_et_message_court(tmp_path):
    rec = _record()
    bilan = ev.evaluate_record(rec, {"numbers": ARRIVEE})
    path = ev.save_evaluation(bilan, rec, tmp_path)
    assert path.exists() and ev.eval_path(rec, tmp_path) == path
    cum = ev.cumulative(ev.load_evaluations(tmp_path))
    assert cum["courses_avec_decision"] == 1 and cum["bons_attendus"] == 2.4
    txt = ev.render_evening(bilan, cum)
    assert "RÉSULTAT" in txt and "attendu 2.4" in txt and "trop peu de courses" in txt


def test_les_enregistrements_de_resultat_ne_sont_pas_des_analyses():
    assert ev.is_analysis(_record())
    assert not ev.is_analysis({"kind": "official_result", "race_id": "x", "classement": [{"a": 1}]})
    assert not ev.is_analysis({**_record(), "apres_course": True}), "analyse tardive : hors statistiques"


class _MultiSession:
    """Simule le PMU : un programme par date, seul celui du jour contient la course."""

    def __init__(self, dates_with_race: set[str]):
        self.calls: list[str] = []
        self.dates_with_race = dates_with_race

    def get(self, url, **kw):
        self.calls.append(url)
        day = url.rstrip("/").split("/")[-1]  # JJMMAAAA
        if day in self.dates_with_race:
            return _Resp(PROGRAMME)
        empty = {"programme": {"reunions": []}}
        return _Resp(empty)


def _old_record(race_id: str, date: str) -> dict:
    rec = _record()
    rec["race_id"] = race_id
    rec["date"] = date
    rec["meta"] = {**rec["meta"], "date": date}
    return rec


def test_courses_anciennes_non_evaluables_ne_bloquent_pas_les_recentes():
    """File mélangée : les vieilles courses introuvables ne doivent pas épuiser la file.

    Bug observé en production : 9 enregistrements d'octobre (hippodrome inconnu) restaient
    « en attente » pour toujours ; chaque passage de l'évaluation du soir retéléchargeait
    leurs programmes PMU sans jamais rien évaluer. Avec la borne, les courses récentes
    sont traitées en priorité et les anciennes ne coûtent plus d'appels API épuisants.
    """
    records = [
        _old_record("20260927-inconnu-c4", "2026-09-27"),
        _old_record("20261004-inconnu-c5", "2026-10-04"),
        _old_record("20261012-inconnu-c4", "2026-10-12"),
        _record(),  # 2026-10-17, course présente dans le fixture
    ]
    session = _MultiSession({"17102026"})
    logs: list[str] = []
    out = ev.fetch_official_results(records, session, log=logs.append, max_api_fetches=2)
    assert "20261017-auteuil-c3" in out, "la course récente doit être évaluée malgré la file encombrée"
    assert len(session.calls) == 2, f"la borne doit limiter les programmes téléchargés ({len(session.calls)} appels)"
    assert any("borne 2 programme(s)" in line for line in logs)


def test_borne_desactivee_par_valeur_negative():
    """max_api_fetches négatif = aucune borne (comportement historique)."""
    records = [_old_record("20261004-inconnu-c5", "2026-10-04"), _record()]
    session = _MultiSession({"17102026"})
    out = ev.fetch_official_results(records, session, log=lambda m: None, max_api_fetches=-1)
    assert "20261017-auteuil-c3" in out
    assert len(session.calls) == 2, "sans borne, tous les programmes sont téléchargés"


def test_borne_par_defaut_lue_dans_lenvironnement(monkeypatch):
    monkeypatch.setenv("HYPERION_MAX_EVAL_FETCHES", "1")
    records = [_old_record("20261004-inconnu-c5", "2026-10-04"), _record()]
    session = _MultiSession({"17102026"})
    ev.fetch_official_results(records, session, log=lambda m: None)
    assert len(session.calls) == 1, "HYPERION_MAX_EVAL_FETCHES doit borner les téléchargements"


def test_meme_jour_partage_ne_consomme_qu_un_seul_programme():
    """Deux courses du même jour = un seul téléchargement de programme, même avec la borne à 1."""
    rec2 = _record()
    rec2["race_id"] = "20261017-auteuil-c9"
    records = [_record(), rec2]
    session = _MultiSession({"17102026"})
    out = ev.fetch_official_results(records, session, log=lambda m: None, max_api_fetches=1)
    assert len(out) == 2 and len(session.calls) == 1


def test_un_programme_en_echec_compte_dans_la_borne(monkeypatch):
    """PMU injoignable : la borne doit compter les échecs, sinon la file repart en boucle.

    Bug repéré en testant la vraie file du dépôt : sans comptage des échecs, 9
    vieilles courses font échouer 9 téléchargements à chaque passage du soir.
    On décompte les PROGRAMMES tentés (distincts), pas les appels HTTP :
    ``fetch_json`` réessaie jusqu'à 3 fois par programme.
    """
    tried: set[str] = set()

    def _dead(url, session, timeout_s=30.0, retries=3):
        tried.add(url)
        raise RuntimeError("PMU injoignable")

    monkeypatch.setattr(ev, "fetch_json", _dead)
    records = [_old_record(f"202610{d:02d}-inconnu-c1", f"2026-10-{d:02d}") for d in range(1, 10)]
    logs: list[str] = []
    ev.fetch_official_results(records, None, log=logs.append, max_api_fetches=4)
    assert len(tried) == 4, "4 programmes au maximum, échecs compris"
    assert any("borne 4 programme(s)" in line for line in logs)


# ---------------------------------------------------------------------------
# Abandon des analyses jamais évaluables (file d'attente qui ne se vide jamais)
# ---------------------------------------------------------------------------


def test_too_old_frontiere_et_sans_date():
    today = dt.date(2026, 12, 2)
    assert not ev.too_old({"race_id": "a", "date": "2026-11-18"}, today, 14), "exactement 14 jours : encore fraîche"
    assert ev.too_old({"race_id": "b", "date": "2026-11-17"}, today, 14), "15 jours : abandonnée"
    assert not ev.too_old({"race_id": "c", "date": "2026-12-02"}, today, 14), "du jour : fraîche"
    assert ev.too_old({"race_id": "d"}, today, 14), "sans date exploitable : abandon immédiate"
    assert ev.too_old({"race_id": "e", "date": "pas-un-date"}, today, 14)


def test_seuil_d_abandon_lu_dans_lenvironnement(monkeypatch):
    monkeypatch.setenv("HYPERION_EVAL_MAX_AGE_DAYS", "30")
    assert ev.max_age_days() == 30
    assert not ev.too_old({"race_id": "a", "date": "2026-11-17"}, dt.date(2026, 12, 2)), "seuil 30 j : encore fraîche"
    monkeypatch.setenv("HYPERION_EVAL_MAX_AGE_DAYS", "bidon")
    assert ev.max_age_days() == ev.EVAL_MAX_AGE_DAYS, "valeur invalide : retour au défaut 14"


def _sauver_deux_analyses(tmp_path, monkeypatch):
    """Deux analyses stockées (une vieille, une du jour) ; retourne leurs race_id."""
    from hyperion.storage import JsonStore

    monkeypatch.chdir(tmp_path)  # data/evaluations (chemin relatif) isolé hors du dépôt
    vieux = _old_record("20260927-inconnu-c4", "2026-09-27")
    frais = _record()
    frais["race_id"] = "20261202-course-du-jour-c1"
    frais["date"] = dt.date.today().isoformat()
    frais["meta"] = {**frais["meta"], "date": frais["date"]}
    JsonStore().save(vieux)
    JsonStore().save(frais)
    return "20260927-inconnu-c4", frais["race_id"]


def test_evaluate_auto_abandonne_sans_aucun_appel_reseau(tmp_path, monkeypatch, capsys):
    """File entièrement vieille : abandon loggué, aucun téléchargement, sortie propre."""
    from hyperion.cli import main
    from hyperion.storage import JsonStore

    monkeypatch.chdir(tmp_path)  # data/evaluations (chemin relatif) isolé hors du dépôt

    def _interdit(*args, **kwargs):
        raise AssertionError("aucun appel réseau ne doit avoir lieu")

    monkeypatch.setattr(ev, "fetch_official_results", _interdit)
    JsonStore().save(_old_record("20260927-inconnu-c4", "2026-09-27"))
    assert main(["evaluate", "--auto"]) == 0
    err = capsys.readouterr().err
    assert "abandonné" in err and "20260927-inconnu-c4" in err
    assert "Aucune course à évaluer." in err


def test_evaluate_auto_ne_conserve_que_les_fraiches(tmp_path, monkeypatch, capsys):
    """File mélangée : seule la course du jour est repartie pour l'API ; la vieille est abandonnée."""
    from hyperion.cli import main
    from hyperion.storage import JsonStore

    monkeypatch.chdir(tmp_path)
    vieux_id, frais_id = _sauver_deux_analyses(tmp_path, monkeypatch)
    capture: dict[str, list] = {}

    def _fake(records, session, log=print):
        capture["ids"] = [str(r.get("race_id")) for r in records]
        return {}

    monkeypatch.setattr(ev, "fetch_official_results", _fake)
    assert main(["evaluate", "--auto"]) == 0
    assert capture["ids"] == [frais_id], "seule la fraîche doit être retéléchargée"
    assert not ev.eval_path({"race_id": vieux_id, "date": "2026-09-27"}).exists()
    err = capsys.readouterr().err
    assert "abandonné" in err and vieux_id in err and frais_id not in err
    assert len(list(JsonStore().runs_dir.rglob("*.json"))) == 2


def test_rattrapage_inclut_une_analyse_tardive_sans_fausser_le_cumul():
    rec = {**_record(), "apres_course": True}
    assert ev.is_analysis(rec, include_after_course=True)
    bilan = ev.evaluate_record(rec, {"numbers": ARRIVEE})
    assert bilan["exclu_des_statistiques"] is True
    assert ev.cumulative([bilan])["courses"] == 0
