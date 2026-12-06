from __future__ import annotations

from hyperion.decision import Decision, Pick
from hyperion.ticket_advisor import build_advice, render


def _decision(count: int = 5, classe: str = "intermédiaire") -> Decision:
    picks = [Pick(f"h{i}", i, f"Cheval {i}", 2.0 + i, 0.30 - i / 100, 0.50, 0.70, i) for i in range(1, count + 1)]
    return Decision(picks=picks, ouverture={"n_eff": 5.0}, classe=classe,
                    p_gagnant_dans_selection=0.8, nb_attendu_dans_top5=3.0,
                    p_au_moins={1: 1.0, 2: 0.9, 3: 0.7}, cote_source="test")


def test_decision_finale_unique_et_budget():
    advice = build_advice(_decision(), game_of_day="4+1", budgets_fcfa=(500, 1_000, 2_000))
    assert advice.status == "jouer"
    assert advice.decision_ticket is not None
    assert len(advice.options) == 1
    assert advice.options[0].game == "4+1"
    assert advice.options[0].total_cost_fcfa <= advice.options[0].budget_fcfa


def test_abstention_si_hors_criteres():
    advice = build_advice(_decision(classe="ouverte"), game_of_day="Tiercé")
    assert advice.status == "abstention"
    assert advice.decision_ticket is None
    assert not advice.options


def test_indetermine_si_jeu_absent():
    advice = build_advice(_decision(), game_of_day=None)
    assert advice.status == "indéterminé"
    assert advice.decision_ticket is None


def test_rendu_ne_presente_pas_des_options():
    text = render(build_advice(_decision(), game_of_day="Quarté"))
    assert "DÉCISION TICKET : JOUER" in text
    assert "Ticket retenu" in text
    assert "Options comparées" not in text


def test_abstention_si_decision_absente_ou_desactivee():
    absent = build_advice(None, game_of_day="4+1")
    disabled = build_advice(_decision(), game_of_day="4+1", enabled=False)
    assert not absent.enabled and not absent.options
    assert not disabled.enabled and not disabled.options
    assert "indéterminé" in render(disabled).lower()
