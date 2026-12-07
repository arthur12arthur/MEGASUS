"""Agrégats financiers historiques des évaluations stockées.

Les arrivées sont séparées des paiements : une évaluation sans dividende officiel
reste comptée dans les décisions et les mises engagées, mais n'entre pas dans les
agrégats de gain, net ou ROI.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence


def _blank() -> dict[str, Any]:
    return {
        "courses": 0, "tickets": 0, "tickets_gagnants": 0,
        "tickets_rentables": 0, "mise_fcfa": 0, "mise_avec_paiement_fcfa": 0,
        "gains_fcfa": 0, "net_fcfa": 0, "roi_pct": None,
        "paiements_indisponibles": 0,
    }


def _add(bucket: dict[str, Any], evaluation: Mapping[str, Any]) -> None:
    tickets = evaluation.get("tickets") or {}
    options = tickets.get("options") or []
    bucket["courses"] += 1
    for ticket in options:
        bucket["tickets"] += 1
        stake = int(ticket.get("mise_fcfa") or 0)
        bucket["mise_fcfa"] += stake
        if ticket.get("gagnant"):
            bucket["tickets_gagnants"] += 1
        if ticket.get("rentable") is True:
            bucket["tickets_rentables"] += 1
        if ticket.get("gain_brut_fcfa") is None:
            bucket["paiements_indisponibles"] += 1
            continue
        bucket["mise_avec_paiement_fcfa"] += stake
        bucket["gains_fcfa"] += int(ticket.get("gain_brut_fcfa") or 0)
        bucket["net_fcfa"] += int(ticket.get("net_fcfa") or 0)


def _finish(bucket: dict[str, Any]) -> dict[str, Any]:
    denominator = bucket["mise_avec_paiement_fcfa"]
    bucket["roi_pct"] = round(bucket["net_fcfa"] / denominator * 100, 2) if denominator else None
    return bucket


def summarize(evaluations: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Retourne le bilan global et les ventilations par jeu et décision.

    Les évaluations marquées ``exclu_des_statistiques`` sont ignorées. Les
    tickets gagnants dont le paiement est inconnu ne sont pas des tickets
    perdants et ne dégradent pas le ROI.
    """
    global_ = _blank()
    by_game: dict[str, dict[str, Any]] = defaultdict(_blank)
    by_status: dict[str, dict[str, Any]] = defaultdict(_blank)
    for evaluation in evaluations:
        if evaluation.get("exclu_des_statistiques"):
            continue
        advice = evaluation.get("conseiller_tickets") or {}
        status = str(advice.get("status") or "indéterminé")
        options = (evaluation.get("tickets") or {}).get("options") or []
        _add(global_, evaluation)
        status_bucket = by_status[status]
        _add(status_bucket, evaluation)
        for option in options:
            game = str(option.get("jeu") or option.get("game") or "indéterminé")
            # Une évaluation peut contenir plusieurs options historiques ; la
            # ventilation par jeu reste déterministe et ne change pas le global.
            one = {"tickets": {"options": [option]}}
            _add(by_game[game], one)
    return {
        "schema_version": "1.0",
        "global": _finish(global_),
        "par_jeu": {k: _finish(v) for k, v in sorted(by_game.items())},
        "par_decision": {k: _finish(v) for k, v in sorted(by_status.items())},
        "note": "ROI et gains calculés uniquement quand un paiement officiel est disponible.",
    }


__all__ = ["summarize"]
