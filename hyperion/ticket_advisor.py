"""Décision déterministe d'un ticket LONAB, sans promesse de gain."""
from __future__ import annotations

from dataclasses import dataclass
from math import comb
from typing import Any, Sequence

from hyperion.decision import Decision, Pick, evaluate_criteria

DEFAULT_BUDGETS_FCFA = (500, 1_000, 2_000)
STAKE_PMUB = {"Tiercé": 200, "Quarté": 200, "4+1": 300, "Couplé PMU'B": 500, "Jumelé ECD": 500, "Trio ECD": 500}
STAKE_ECD = 500
GAME_SIZE = {"Tiercé": 3, "Quarté": 4, "4+1": 5, "Couplé PMU'B": 2, "Jumelé ECD": 2, "Trio ECD": 3}

@dataclass(frozen=True)
class TicketOption:
    label: str
    operator: str
    game: str
    bases: tuple[Pick, ...]
    associates: tuple[Pick, ...]
    pool: tuple[Pick, ...]
    lines: int
    unit_stake_fcfa: int
    total_cost_fcfa: int
    objective: str
    coverage: str
    risk: str
    budget_fcfa: int
    formula: str
    def as_dict(self) -> dict[str, Any]:
        return {"label": self.label, "operator": self.operator, "game": self.game,
                "bases": [_pick_dict(p) for p in self.bases],
                "associates": [_pick_dict(p) for p in self.associates],
                "pool": [_pick_dict(p) for p in self.pool], "lines": self.lines,
                "unit_stake_fcfa": self.unit_stake_fcfa, "total_cost_fcfa": self.total_cost_fcfa,
                "objective": self.objective, "coverage": self.coverage, "risk": self.risk,
                "budget_fcfa": self.budget_fcfa, "formula": self.formula}

@dataclass(frozen=True)
class TicketAdvice:
    enabled: bool
    game_of_day: str | None
    bases: tuple[Pick, ...]
    complements: tuple[Pick, ...]
    outsiders: tuple[Pick, ...]
    options: tuple[TicketOption, ...]
    notes: tuple[str, ...]
    status: str = "indéterminé"
    decision_ticket: TicketOption | None = None
    reason: str = ""
    def as_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "status": self.status, "game_of_day": self.game_of_day,
                "decision_ticket": self.decision_ticket.as_dict() if self.decision_ticket else None,
                "bases": [_pick_dict(p) for p in self.bases],
                "complements": [_pick_dict(p) for p in self.complements],
                "outsiders": [_pick_dict(p) for p in self.outsiders],
                "options": [o.as_dict() for o in self.options],
                "notes": list(self.notes), "reason": self.reason}

def build_advice(decision: Decision | None, *, game_of_day: str | None,
                 budgets_fcfa: Sequence[int] = DEFAULT_BUDGETS_FCFA,
                 enabled: bool = True) -> TicketAdvice:
    picks = tuple(decision.picks if decision else ())
    bases, complements, outsiders = picks[:2], picks[2:5], picks[5:]
    notes = ["Une seule décision de jeu est publiée ; les variantes ne sont plus présentées comme des recommandations.",
             "Aucun gain n'est estimé : le paiement dépend du rapport officiel LONAB."]
    if not enabled:
        return TicketAdvice(False, game_of_day, bases, complements, outsiders, (), tuple(notes), "indéterminé", None, "conseiller désactivé")
    if not decision:
        return TicketAdvice(False, game_of_day, bases, complements, outsiders, (), tuple(notes), "indéterminé", None, "décision de course indisponible")
    criteria = evaluate_criteria(decision)
    if not all(c["respecte"] for c in criteria):
        failed = "; ".join(c["critere"] for c in criteria if not c["respecte"])
        return TicketAdvice(True, game_of_day, bases, complements, outsiders, (), tuple(notes), "abstention", None,
                            f"course hors critères : {failed}")
    if game_of_day not in GAME_SIZE:
        return TicketAdvice(True, game_of_day, bases, complements, outsiders, (), tuple(notes), "indéterminé", None,
                            "type de jeu propre à la course non identifié")
    size = GAME_SIZE[game_of_day]
    unit = STAKE_PMUB[game_of_day]
    if len(bases) < 2 or len(picks) < size:
        return TicketAdvice(True, game_of_day, bases, complements, outsiders, (), tuple(notes), "abstention", None,
                            f"sélection insuffisante pour {game_of_day}")
    budgets = tuple(sorted({int(b) for b in budgets_fcfa if int(b) > 0}))
    selected = None
    for budget in budgets:
        associates = _largest_associates(size - len(bases), picks[2:], unit, budget)
        if len(associates) >= size - len(bases):
            pool = bases + associates
            lines = comb(len(associates), size - len(bases))
            selected = TicketOption(
                label=f"Décision finale — {game_of_day}", operator="LONAB ECD" if "ECD" in game_of_day else "LONAB PMU'B", game=game_of_day,
                bases=bases, associates=associates, pool=pool, lines=lines,
                unit_stake_fcfa=unit, total_cost_fcfa=lines * unit, budget_fcfa=budget,
                objective=f"Retenir {game_of_day} selon les critères validés de la course.",
                coverage=f"{len(pool)} chevaux, {lines} ligne(s)",
                risk=f"les {size} premiers doivent être couverts selon la règle {game_of_day}",
                formula=f"2 bases + champ réduit {game_of_day}")
            break
    if selected is None:
        return TicketAdvice(True, game_of_day, bases, complements, outsiders, (), tuple(notes), "abstention", None,
                            "aucune ligne ne respecte le budget configuré")
    return TicketAdvice(True, game_of_day, bases, complements, outsiders, (selected,), tuple(notes), "jouer", selected,
                        "critères de course respectés et ligne dans le budget")

def render(advice: TicketAdvice) -> str:
    if not advice.enabled:
        return "DÉCISION TICKET : indéterminé — conseiller désactivé."
    lines = [f"DÉCISION TICKET : {advice.status.upper()}", f"Jeu de la course : {advice.game_of_day or 'non identifié'}",
             f"Justification : {advice.reason}"]
    if advice.decision_ticket:
        o = advice.decision_ticket
        lines += [f"Ticket retenu : {o.game} — bases {_names(o.bases)} — associés {_names(o.associates)}",
                  f"Mise : {o.total_cost_fcfa} FCFA ({o.lines} ligne(s) × {o.unit_stake_fcfa} FCFA)",
                  f"Couverture : {o.coverage}"]
    else:
        lines.append("Aucune mise ne doit être engagée.")
    lines.append("Le résultat financier sera calculé uniquement avec un paiement officiel LONAB disponible.")
    return "\n".join(lines)

def _largest_associates(needed: int, candidates: Sequence[Pick], unit: int, budget: int) -> tuple[Pick, ...]:
    if needed <= 0:
        return ()
    largest = 0
    for count in range(needed, len(candidates) + 1):
        if comb(count, needed) * unit <= budget: largest = count
        else: break
    return tuple(candidates[:largest])

def _pick_dict(pick: Pick) -> dict[str, Any]:
    return {"horse_id": pick.horse_id, "number": pick.number, "name": pick.name, "odds": pick.odds,
            "p_win": pick.p_win, "p_top3": pick.p_top3, "p_top5": pick.p_top5, "system_rank": pick.system_rank}

def _names(picks: Sequence[Pick]) -> str:
    return " · ".join(f"n°{p.number} {p.name}" if p.number is not None else p.name for p in picks)

__all__ = ["TicketAdvice", "TicketOption", "build_advice", "render", "DEFAULT_BUDGETS_FCFA"]
