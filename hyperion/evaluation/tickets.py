"""Évaluation déterministe des tickets conseillés.

Le module sépare volontairement trois notions :
* une ligne peut correspondre à l'arrivée officielle ;
* un rapport officiel peut chiffrer cette ligne ;
* la rentabilité ne peut être calculée que dans le second cas.

Aucun montant n'est déduit d'une cote, d'une probabilité ou d'une règle supposée.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any, Mapping, Sequence


_GAME_SIZE = {"Tiercé": 3, "Quarté": 4, "4+1": 5, "Trio ECD": 3}


def evaluate_tickets(
    record: Mapping[str, Any],
    arrival: Sequence[int],
    payments: Any = None,
) -> dict[str, Any]:
    """Évalue toutes les options ``conseiller_tickets`` d'un rapport.

    ``payments`` est un rapport officiel normalisé ou brut. Le format accepté est
    soit une liste PMU contenant ``typePari`` et ``rapports``, soit une séquence
    de lignes ``{game, category, combination, payout_fcfa}``. En son absence,
    le résultat financier reste explicitement indisponible.
    """
    advice = record.get("conseiller_tickets") or {}
    options = advice.get("options") or []
    arrival = tuple(int(n) for n in arrival)
    evaluated: list[dict[str, Any]] = []
    for option in options:
        evaluated.append(_evaluate_option(option, arrival, payments))
    return {
        "options": evaluated,
        "mise_totale_fcfa": sum(int(row["mise_fcfa"]) for row in evaluated),
        "gain_brut_fcfa": _sum_or_none(evaluated, "gain_brut_fcfa"),
        "net_fcfa": _sum_or_none(evaluated, "net_fcfa"),
        "rentable": _overall_profitability(evaluated),
        "paiement_officiel_disponible": bool(payments),
        "statut": "calcule" if payments else "paiement_officiel_indisponible",
    }


def _evaluate_option(option: Mapping[str, Any], arrival: Sequence[int], payments: Any) -> dict[str, Any]:
    game = str(option.get("game") or "")
    unit = int(option.get("unit_stake_fcfa") or 0)
    declared_cost = int(option.get("total_cost_fcfa") or 0)
    lines = _lines(option, game)
    outcomes: list[dict[str, Any]] = []
    for line in lines:
        category = _category(game, line, arrival)
        payment = _find_payment(payments, game, category, line, arrival)
        gain = _payment_amount(payment, unit)
        outcomes.append({
            "combinaison": list(line),
            "categorie": category,
            "gagnante": category is not None,
            "gain_brut_fcfa": gain,
            "paiement_officiel": payment is not None,
        })
    winning = [row for row in outcomes if row["gagnante"]]
    if not winning:
        gain_total = 0 if payments else None
    elif all(row["gain_brut_fcfa"] is not None for row in winning):
        gain_total = sum(int(row["gain_brut_fcfa"]) for row in winning)
    else:
        gain_total = None
    net = None if gain_total is None else gain_total - declared_cost
    return {
        "label": option.get("label"),
        "jeu": game,
        "operator": option.get("operator"),
        "lignes": len(lines),
        "mise_fcfa": declared_cost,
        "lignes_gagnantes": sum(1 for row in outcomes if row["gagnante"]),
        "gagnant": any(row["gagnante"] for row in outcomes),
        "gain_brut_fcfa": gain_total,
        "net_fcfa": net,
        "rentable": None if net is None else net > 0,
        "rentabilite_pct": None if net is None or declared_cost <= 0 else round(net / declared_cost * 100, 2),
        "statut": "gagnant_paiement_indisponible" if any(r["gagnante"] for r in outcomes) and gain_total is None
        else "gagnant" if any(r["gagnante"] for r in outcomes)
        else "perdant",
        "details": outcomes,
    }


def _lines(option: Mapping[str, Any], game: str) -> list[tuple[int, ...]]:
    def nums(key: str) -> tuple[int, ...]:
        return tuple(int(p["number"]) for p in option.get(key) or [] if p.get("number") is not None)

    bases, associates, pool = nums("bases"), nums("associates"), nums("pool")
    size = _GAME_SIZE.get(game, 2 if "Couplé" in game or "Jumelé" in game else 0)
    if not size:
        return []
    needed = size - len(bases)
    if bases and needed >= 0 and len(associates) >= needed:
        return [tuple(bases) + tuple(extra) for extra in combinations(associates, needed)]
    return [tuple(line) for line in combinations(pool, size)]


def _category(game: str, line: Sequence[int], arrival: Sequence[int]) -> str | None:
    chosen = set(line)
    top2, top3, top4, top5 = set(arrival[:2]), set(arrival[:3]), set(arrival[:4]), set(arrival[:5])
    if "Couplé" in game:
        if chosen == top2:
            return "gagnant"
        return "placé" if len(line) == 2 and chosen <= top3 else None
    if "Jumelé" in game:
        if chosen == top2:
            return "gagnant"
        return "placé" if len(line) == 2 and chosen <= top3 else None
    if game == "Trio ECD":
        return "trio" if chosen == top3 else None
    if game == "Tiercé":
        return "désordre" if chosen == top3 else None
    if game == "Quarté":
        return "désordre" if chosen == top4 else None
    if game == "4+1":
        if chosen == top5:
            return "désordre"
        if len(line) == 5 and len(chosen & top4) == 4 and len(chosen & top5) == 4:
            return "bonus"
    return None


def _payment_amount(payment: Mapping[str, Any] | None, unit_stake: int) -> int | None:
    if payment is None:
        return None
    if payment.get("payout_fcfa") is not None:
        return int(round(float(payment["payout_fcfa"])))
    value = payment.get("dividendePourUneMiseDeBase")
    if value is None:
        value = payment.get("dividende")
    if value is None:
        return None
    base = payment.get("miseBase") or payment.get("payment_mise_base") or unit_stake
    return int(round(float(value) * unit_stake / float(base)))


def _find_payment(payments: Any, game: str, category: str | None, line: Sequence[int], arrival: Sequence[int]) -> Mapping[str, Any] | None:
    if not payments or not category:
        return None
    target = "-".join(str(n) for n in line)
    aliases = _aliases(game, category)
    rows = payments if isinstance(payments, list) else payments.get("reports", []) if isinstance(payments, Mapping) else []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("game") or "") == game and str(row.get("category") or "") == category:
            combination = str(row.get("combination") or row.get("combinaison") or "")
            if not combination or _same_combination(combination, target, line, arrival):
                return row
        label = " ".join(str(row.get(k) or "") for k in ("typePari", "game", "category", "libelle")).lower()
        if not any(alias in label for alias in aliases):
            continue
        reports = row.get("rapports") if isinstance(row.get("rapports"), list) else [row]
        for report in reports:
            combination = str(report.get("combinaison") or report.get("combination") or "")
            if not combination or _same_combination(combination, target, line, arrival):
                return {**row, **report}
    return None


def _aliases(game: str, category: str) -> tuple[str, ...]:
    names = {
        ("Couplé PMU'B", "gagnant"): ("couple_gagnant", "gagnant"),
        ("Couplé PMU'B", "placé"): ("couple_place", "place"),
        ("Jumelé ECD", "gagnant"): ("jum gagnant", "couple_gagnant"),
        ("Jumelé ECD", "placé"): ("jumele place", "couple_place"),
        ("Trio ECD", "trio"): ("trio",),
        ("Tiercé", "désordre"): ("tierce", "desordre"),
        ("Quarté", "désordre"): ("quarte", "desordre"),
        ("4+1", "désordre"): ("desordre",),
        ("4+1", "bonus"): ("bonus",),
    }
    return names.get((game, category), (category.lower(),))


def _same_combination(raw: str, target: str, line: Sequence[int], arrival: Sequence[int]) -> bool:
    if raw.upper() in {"", "TOUS", "ARRIVEE", "ARRIVÉE"}:
        return True
    try:
        nums = tuple(int(part) for part in raw.replace("/", "-").split("-") if part.strip().isdigit())
    except ValueError:
        return raw == target
    return set(nums) == set(line) or tuple(nums) == tuple(line) or set(nums) == set(arrival[:len(line)])


def _sum_or_none(rows: Sequence[Mapping[str, Any]], key: str) -> int | None:
    values = [row.get(key) for row in rows]
    return None if any(value is None for value in values) else sum(int(value) for value in values)


def _overall_profitability(rows: Sequence[Mapping[str, Any]]) -> bool | None:
    if not rows or any(row.get("rentable") is None for row in rows):
        return None
    return sum(int(row.get("net_fcfa") or 0) for row in rows) > 0


__all__ = ["evaluate_tickets"]
