"""Conseiller de tickets locaux pour MEGASUS V1.

Ce module ne modifie pas le classement Hyperion et ne promet aucun gain.
Il transforme la sélection déjà produite par ``Decision`` en scénarios
transparents de tickets, avec calcul de lignes et de coût selon les mises
locales documentées. Les montants de gains ne sont jamais calculés ici.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import comb
from typing import Any, Sequence

from hyperion.decision import Decision, Pick


DEFAULT_BUDGETS_FCFA = (500, 1_000, 2_000)
STAKE_PMUB = {"Tiercé": 200, "Quarté": 200, "4+1": 300, "Couplé": 500}
STAKE_ECD = 500


@dataclass(frozen=True)
class TicketOption:
    """Une structure de ticket indicative et chiffrée."""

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
        return {
            "label": self.label,
            "operator": self.operator,
            "game": self.game,
            "bases": [_pick_dict(p) for p in self.bases],
            "associates": [_pick_dict(p) for p in self.associates],
            "pool": [_pick_dict(p) for p in self.pool],
            "lines": self.lines,
            "unit_stake_fcfa": self.unit_stake_fcfa,
            "total_cost_fcfa": self.total_cost_fcfa,
            "objective": self.objective,
            "coverage": self.coverage,
            "risk": self.risk,
            "budget_fcfa": self.budget_fcfa,
            "formula": self.formula,
        }


@dataclass(frozen=True)
class TicketAdvice:
    """Conseil complet, sérialisable dans le run et le rapport."""

    enabled: bool
    game_of_day: str | None
    bases: tuple[Pick, ...]
    complements: tuple[Pick, ...]
    outsiders: tuple[Pick, ...]
    options: tuple[TicketOption, ...]
    notes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "game_of_day": self.game_of_day,
            "bases": [_pick_dict(p) for p in self.bases],
            "complements": [_pick_dict(p) for p in self.complements],
            "outsiders": [_pick_dict(p) for p in self.outsiders],
            "options": [option.as_dict() for option in self.options],
            "notes": list(self.notes),
        }


def build_advice(
    decision: Decision | None,
    *,
    game_of_day: str | None,
    budgets_fcfa: Sequence[int] = DEFAULT_BUDGETS_FCFA,
    enabled: bool = True,
) -> TicketAdvice:
    """Construit des options à partir de la décision existante.

    Les deux premiers picks deviennent les bases quand ils existent. Les picks
    suivants sont des compléments puis des outsiders. Les scénarios sont des
    structures de ticket : ils ne contiennent aucun rapport de gain.
    """
    picks = tuple(decision.picks if decision else ())
    bases = picks[:2]
    complements = picks[2:5]
    outsiders = picks[5:]
    notes: list[str] = [
        "Structure indicative calculée à partir de la décision existante.",
        "Aucun gain n'est estimé et aucune mise réelle n'est déclenchée.",
        "Le Couplé PMU'B et le Jumelé ECD sont des jeux distincts.",
        "X signifie une position laissée ouverte dans une formule à champ ; ce n'est pas un cheval garanti.",
        "Simple gagnant et Simple placé sont distingués mais non chiffrés en V1 : mise locale à confirmer.",
    ]
    if not enabled or not picks:
        return TicketAdvice(False, game_of_day, bases, complements, outsiders, (), tuple(notes))
    if len(bases) < 2:
        notes.append("Deux bases fiables ne sont pas disponibles : conseil limité.")

    options: list[TicketOption] = []
    budget_values = tuple(sorted({int(b) for b in budgets_fcfa if int(b) > 0}))

    # Jeu local simple à petit budget : deux bases, une ligne.
    if len(bases) >= 2:
        options.append(
            TicketOption(
                label="Ticket à petit budget",
                operator="LONAB",
                game="Couplé PMU'B",
                bases=bases,
                associates=(),
                pool=bases,
                lines=1,
                unit_stake_fcfa=STAKE_PMUB["Couplé"],
                total_cost_fcfa=STAKE_PMUB["Couplé"],
                objective="Exploiter les deux bases sans exiger trois à cinq chevaux.",
                coverage="deux bases uniquement",
                risk="les compléments ne sont pas couverts",
                budget_fcfa=STAKE_PMUB["Couplé"],
                formula="une combinaison de 2 chevaux",
            )
        )
        options.append(
            TicketOption(
                label="Alternative ECD à petit budget",
                operator="LONAB ECD",
                game="Jumelé ECD",
                bases=bases,
                associates=(),
                pool=bases,
                lines=1,
                unit_stake_fcfa=STAKE_ECD,
                total_cost_fcfa=STAKE_ECD,
                objective="Comparer le jeu ECD distinct du Couplé PMU'B.",
                coverage="deux bases uniquement",
                risk="disponibilité ECD et paiement à confirmer selon la course",
                budget_fcfa=STAKE_ECD,
                formula="une combinaison de 2 chevaux",
            )
        )

    # Trio ECD : base 1 + compléments, dans les budgets qui le permettent.
    if len(picks) >= 3:
        for budget in budget_values:
            associates = _largest_associates(
                base_count=1,
                positions=3,
                candidates=picks[1:],
                unit_stake=STAKE_ECD,
                budget=budget,
            )
            if len(associates) < 2:
                continue
            pool = (picks[0],) + associates
            lines = comb(len(pool), 3)
            options.append(
                TicketOption(
                    label=f"Ticket équilibré à {budget} FCFA",
                    operator="LONAB ECD",
                    game="Trio ECD",
                    bases=(picks[0],),
                    associates=associates,
                    pool=pool,
                    lines=lines,
                    unit_stake_fcfa=STAKE_ECD,
                    total_cost_fcfa=lines * STAKE_ECD,
                    objective="Utiliser une base et couvrir plusieurs compléments.",
                    coverage=f"{len(pool)} chevaux, {lines} combinaisons",
                    risk="le Trio exige trois chevaux parmi la sélection",
                    budget_fcfa=budget,
                    formula="base + champ Trio sans ordre",
                )
            )

    # Jeu principal LONAB du jour : champ réduit indicatif avec 2 bases.
    game = game_of_day if game_of_day in STAKE_PMUB else None
    positions = {"Tiercé": 3, "Quarté": 4, "4+1": 5}.get(game or "")
    if game and positions and len(bases) >= 2:
        unit = STAKE_PMUB[game]
        for budget in budget_values:
            associates = _largest_associates(
                base_count=len(bases),
                positions=positions,
                candidates=picks[2:],
                unit_stake=unit,
                budget=budget,
            )
            if len(associates) < positions - len(bases):
                continue
            pool = bases + associates
            lines = comb(len(associates), positions - len(bases))
            cost = lines * unit
            options.append(
                TicketOption(
                    label=f"{game} réduit à {budget} FCFA",
                    operator="LONAB PMU'B",
                    game=game,
                    bases=bases,
                    associates=associates,
                    pool=pool,
                    lines=lines,
                    unit_stake_fcfa=unit,
                    total_cost_fcfa=cost,
                    objective=f"Couvrir {game} autour des deux bases.",
                    coverage=f"{len(pool)} chevaux, {lines} ligne(s)",
                    risk=f"dépendance à {positions} chevaux corrects selon la règle {game}",
                    budget_fcfa=budget,
                    formula="2 bases + champ réduit indicatif",
                )
            )

    # Ne conserver qu'une option par couple budget/jeu et supprimer les coûts hors budget.
    options = [option for option in options if option.total_cost_fcfa <= max(option.budget_fcfa, 500)]
    if not options:
        notes.append("Aucune structure calculée dans les budgets fournis : abstention conseillée.")
    return TicketAdvice(True, game_of_day, bases, complements, outsiders, tuple(options), tuple(notes))


def render(advice: TicketAdvice) -> str:
    """Rendu court pour Telegram, Gmail et le rapport de course."""
    if not advice.enabled:
        return "CONSEILLER DE TICKETS : indisponible (décision insuffisante)."
    lines = [
        "CONSEILLER DE TICKETS — structure indicative",
        "Bases : " + _names(advice.bases),
        "Compléments : " + _names(advice.complements),
        "Outsiders : " + (_names(advice.outsiders) or "non déterminés"),
        "",
    ]
    if advice.options:
        lines.append("Options comparées :")
        for option in advice.options:
            lines.append(
                f"· {option.label} — {option.game} / {option.operator} | "
                f"B:{_names(option.bases) or '—'} | A:{_names(option.associates) or '—'} | "
                f"Lignes: {option.lines} × {option.unit_stake_fcfa} = {option.total_cost_fcfa} FCFA | "
                f"{option.formula}"
            )
    else:
        lines.append("Aucune option ne respecte les budgets : abstention conseillée.")
    lines.extend(
        [
            "",
            "X = position laissée ouverte dans le champ ; X ne garantit ni un cheval ni un gain.",
            "Simple gagnant / Simple placé : jeux distincts, non chiffrés ici (mise locale à confirmer).",
            "⚠ Aucun gain n'est garanti. Le coût est calculé, le paiement dépend du règlement et du rapport officiel.",
        ]
    )
    return "\n".join(lines)


def _largest_associates(
    *, base_count: int, positions: int, candidates: Sequence[Pick], unit_stake: int, budget: int
) -> tuple[Pick, ...]:
    needed = positions - base_count
    if needed <= 0:
        return ()
    largest = 0
    for count in range(needed, len(candidates) + 1):
        lines = comb(count, needed)
        if lines * unit_stake <= budget:
            largest = count
        else:
            break
    return tuple(candidates[:largest])


def _pick_dict(pick: Pick) -> dict[str, Any]:
    return {
        "horse_id": pick.horse_id,
        "number": pick.number,
        "name": pick.name,
        "odds": pick.odds,
        "p_win": pick.p_win,
        "p_top3": pick.p_top3,
        "p_top5": pick.p_top5,
        "system_rank": pick.system_rank,
    }


def _names(picks: Sequence[Pick]) -> str:
    return " · ".join(
        f"n°{pick.number} {pick.name}" if pick.number is not None else pick.name for pick in picks
    )


__all__ = ["TicketAdvice", "TicketOption", "build_advice", "render", "DEFAULT_BUDGETS_FCFA"]
