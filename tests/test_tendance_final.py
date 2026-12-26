import json

from hyperion.evaluation import results as ev
from hyperion.evaluation.bilan import comparaison, construire, sans_doublons


def fiche(sel, **extra):
    return {"race_id": "20990101-x-r1c1", "date": "2099-01-01", "meta": {"name": "Prix X"},
            "decision": {"selection": [{"numero": n} for n in sel], "classe": "lisible",
                         "nb_attendu_dans_top5": 2.0, "p_gagnant_dans_selection": 0.6},
            "classement": [{"numero": n, "horse_id": f"h{n}"} for n in sel], **extra}


def noter(record, racine):
    bilan = ev.evaluate_record(record, {"numbers": [1, 2, 3, 4, 5], "payments": None})
    ev.save_evaluation(bilan, record, racine / "data/evaluations")
    dossier = racine / "data/runs/2099/01/01"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / f"{record['race_id']}.json").write_text(json.dumps(record))
    return bilan


def test_les_deux_versions_sont_notees_sans_etre_additionnees(tmp_path):
    final = fiche([1, 2, 3, 8, 9])
    ev.conserver_tendance(fiche([1, 6, 7, 8, 9], provisoire=True), final)
    b = noter(final, tmp_path)
    assert (b["type"], b["bons_dans_top5"], b["tendance"]["bons_dans_top5"]) == ("final", 3, 1)
    cum = ev.cumulative([b])
    assert cum["courses"] == 1 and cum["tendance"]["courses"] == 1
    assert cum["bons_reels"] == 3 and cum["tendance"]["bons_reels"] == 1
    assert "Tendance du matin (" in ev.render_evening(b, cum)
    assert comparaison(tmp_path) == [("2099-01-01", "Prix X", 1, 3)]
    construire(tmp_path)
    assert len(json.loads((tmp_path / "data/metrics/bilan_tendance.json").read_text())) == 1


def test_tendance_seule_nest_pas_comptee_comme_final(tmp_path):
    b = noter(fiche([1, 2, 7, 8, 9], provisoire=True), tmp_path)
    assert sans_doublons(tmp_path, "final") == []
    assert comparaison(tmp_path) == [("2099-01-01", "Prix X", 2, None)]
    assert ev.cumulative([b])["courses"] == 0


def test_final_tardif_exclu_mais_tendance_gardee(tmp_path):
    tard = fiche([1, 2, 3, 4, 5], apres_course=True)
    ev.conserver_tendance(fiche([1, 6, 7, 8, 9], provisoire=True), tard)
    b = noter(tard, tmp_path)
    cum = ev.cumulative([{**b, "exclu_des_statistiques": True}])
    assert cum["courses"] == 0 and cum["tendance"]["courses"] == 1
