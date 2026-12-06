from __future__ import annotations

from hyperion.evaluation.tickets import evaluate_tickets


def pick(number: int) -> dict:
    return {"number": number, "name": f"Cheval {number}"}


def record(*options: dict) -> dict:
    return {"conseiller_tickets": {"options": list(options)}}


def option(game: str, bases: list[int], associates: list[int] = (), cost: int = 500) -> dict:
    bases = list(bases)
    associates = list(associates)
    pool = bases + associates
    return {
        "label": game,
        "operator": "LONAB",
        "game": game,
        "bases": [pick(n) for n in bases],
        "associates": [pick(n) for n in associates],
        "pool": [pick(n) for n in pool],
        "lines": 1 if not associates else len(associates),
        "unit_stake_fcfa": cost,
        "total_cost_fcfa": cost * (1 if not associates else len(associates)),
    }


def test_ticket_perdant_et_mise_totale():
    result = evaluate_tickets(record(option("Couplé PMU'B", [8, 9])), [1, 2, 3, 4, 5])
    ticket = result["options"][0]
    assert ticket["gagnant"] is False
    assert ticket["mise_fcfa"] == 500
    assert ticket["gain_brut_fcfa"] is None
    assert result["mise_totale_fcfa"] == 500
    assert result["rentable"] is None


def test_ticket_gagnant_sans_paiement_reste_non_chiffre():
    result = evaluate_tickets(record(option("Trio ECD", [1], [2, 3])), [1, 2, 3, 4, 5])
    ticket = result["options"][0]
    assert ticket["gagnant"] is True
    assert ticket["statut"] == "gagnant_paiement_indisponible"
    assert ticket["gain_brut_fcfa"] is None
    assert ticket["net_fcfa"] is None


def test_paiement_officiel_et_rentabilite_positive():
    opt = option("Couplé PMU'B", [1, 2], cost=500)
    payments = [{
        "typePari": "COUPLE_GAGNANT",
        "miseBase": 500,
        "rapports": [{"combinaison": "1-2", "dividendePourUneMiseDeBase": 1800}],
    }]
    result = evaluate_tickets(record(opt), [1, 2, 8, 9, 10], payments)
    ticket = result["options"][0]
    assert ticket["gain_brut_fcfa"] == 1800
    assert ticket["net_fcfa"] == 1300
    assert ticket["rentable"] is True
    assert ticket["rentabilite_pct"] == 260.0


def test_plusieurs_lignes_et_rentabilite_negative():
    opt = option("Tiercé", [1, 2], [3, 8], cost=200)
    payments = [{
        "typePari": "TIERCE",
        "miseBase": 200,
        "rapports": [{"libelle": "Tiercé Désordre", "combinaison": "1-2-3", "dividende": 100}],
    }]
    result = evaluate_tickets(record(opt), [1, 2, 3, 4, 5], payments)
    ticket = result["options"][0]
    assert ticket["lignes"] == 2
    assert ticket["lignes_gagnantes"] == 1
    assert ticket["mise_fcfa"] == 400
    assert ticket["gain_brut_fcfa"] == 100
    assert ticket["net_fcfa"] == -300
    assert ticket["rentable"] is False
