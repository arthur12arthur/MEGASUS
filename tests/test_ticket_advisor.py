from __future__ import annotations

from hyperion.decision import Decision, Pick
from hyperion.ticket_advisor import build_advice, render


def _decision(count: int = 5) -> Decision:
    picks = [
        Pick(f"h{i}", i, f"Cheval {i}", 2.0 + i, 0.30 - i / 100, 0.50, 0.70, i)
        for i in range(1, count + 1)
    ]
    return Decision(
        picks=picks,
        ouverture={"n_eff": 5.0, "entropie_norm": 0.8, "p_favori": 0.3, "ratio_1_2": 1.1},
        classe="intermédiaire",
        p_gagnant_dans_selection=0.8,
        nb_attendu_dans_top5=3.0,
        p_au_moins={1: 1.0, 2: 0.9, 3: 0.7},
        cote_source="test",
    )


def test_conseiller_identifie_bases_complements_et_outsiders():
    advice = build_advice(_decision(7), game_of_day="Tiercé")

    assert [pick.number for pick in advice.bases] == [1, 2]
    assert [pick.number for pick in advice.complements] == [3, 4, 5]
    assert [pick.number for pick in advice.outsiders] == [6, 7]


def test_couts_et_lignes_sont_exactement_calcules():
    advice = build_advice(_decision(), game_of_day="4+1", budgets_fcfa=(500, 1_000, 2_000))

    couple = next(option for option in advice.options if option.game == "Couplé PMU'B")
    assert (couple.lines, couple.unit_stake_fcfa, couple.total_cost_fcfa) == (1, 500, 500)

    trio = next(option for option in advice.options if option.game == "Trio ECD" and option.budget_fcfa == 500)
    assert [pick.number for pick in trio.associates] == [2, 3]
    assert (trio.lines, trio.total_cost_fcfa) == (1, 500)

    reduced = next(option for option in advice.options if option.game == "4+1")
    assert [pick.number for pick in reduced.associates] == [3, 4, 5]
    assert (reduced.lines, reduced.unit_stake_fcfa, reduced.total_cost_fcfa) == (1, 300, 300)


def test_noms_de_jeux_pmu_b_et_ecd_ne_sont_pas_confondus():
    advice = build_advice(_decision(), game_of_day="Quarté")
    games = {option.game for option in advice.options}

    assert "Couplé PMU'B" in games
    assert "Jumelé ECD" in games
    assert "Trio ECD" in games
    assert "Quarté" in games


def test_rendu_explique_x_et_absence_de_garantie():
    text = render(build_advice(_decision(), game_of_day="Tiercé"))

    assert "Lignes" in text
    assert "FCFA" in text
    assert "X = position laissée ouverte" in text
    assert "Aucun gain n'est garanti" in text
    assert "Couplé PMU'B" in text


def test_abstention_si_decision_absente_ou_desactivee():
    absent = build_advice(None, game_of_day="4+1")
    disabled = build_advice(_decision(), game_of_day="4+1", enabled=False)

    assert not absent.enabled and not absent.options
    assert not disabled.enabled and not disabled.options
    assert "indisponible" in render(disabled)
