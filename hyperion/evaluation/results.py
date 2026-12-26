"""Évaluation du soir branchée sur l'arrivée officielle PMU (programme du jour).

Pour chaque rapport stocké : retrouver la course dans le programme PMU, lire l'arrivée
définitive, comparer à la sélection du moteur de décision, au classement du système et au
favori du marché, puis ENREGISTRER le bilan (data/evaluations/). Le cumul compare le
prédit à l'observé : c'est la boucle de contrôle du moteur.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

from hyperion.history import API_BASE, fetch_json
from hyperion.models import OfficialResult
from hyperion.pmu import resolve_race
from hyperion.evaluation.tickets import evaluate_tickets

EVAL_DIR = Path("data/evaluations")


def is_analysis(record: Mapping[str, Any], include_after_course: bool = False) -> bool:
    # Les analyses faites APRES le départ restent exclues des statistiques,
    # mais peuvent désormais recevoir leur résultat officiel lors du rattrapage.
    return (
        bool(record.get("classement"))
        and record.get("kind") != "official_result"
        and (include_after_course or not record.get("apres_course"))
    )


def instantane(record: Mapping[str, Any]) -> dict[str, Any]:
    """Copie réduite d'une tendance, gardée dans la fiche quand une autre analyse la remplace."""
    return {k: record.get(k) for k in ("decision", "classement", "stored_at")}


def conserver_tendance(ancien: Mapping[str, Any] | None, nouveau: dict[str, Any]) -> None:
    """Reporte la tendance du matin de l'ancienne fiche dans la nouvelle."""
    if not ancien or nouveau.get("provisoire"):
        return
    tendance = ancien.get("tendance")
    if not tendance and ancien.get("provisoire") and not ancien.get("apres_course"):
        tendance = instantane(ancien)
    if tendance:
        nouveau["tendance"] = tendance


def noter_tendance(tendance: Mapping[str, Any], numbers: Sequence[int]) -> dict[str, Any]:
    """Note la tendance sur la même arrivée que le pronostic final."""
    dec = tendance.get("decision") or {}
    selection = [s.get("numero") for s in dec.get("selection") or [] if s.get("numero") is not None]
    ranking = [r.get("numero") for r in tendance.get("classement") or []]
    out: dict[str, Any] = {
        "systeme_gagnant_en_tete": bool(ranking and ranking[0] == numbers[0]),
        "systeme_gagnant_dans_top5": numbers[0] in ranking[:5],
    }
    if selection:
        out.update({
            "selection": selection, "classe": dec.get("classe"),
            "bons_dans_top5": len(set(numbers[:5]) & set(selection)),
            "gagnant_dans_selection": numbers[0] in selection,
            "attendu_bons": dec.get("nb_attendu_dans_top5"),
        })
    return out


def _numbers_to_ids(record: Mapping[str, Any]) -> dict[int, str]:
    out: dict[int, str] = {}
    for sig in (record.get("marketwatch") or {}).get("signals", []):
        if sig.get("number") is not None and sig.get("horse_id"):
            out[int(sig["number"])] = str(sig["horse_id"])
    for row in record.get("classement") or []:
        if row.get("numero") is not None and row.get("horse_id"):
            out.setdefault(int(row["numero"]), str(row["horse_id"]))
    return out


def eval_path(record: Mapping[str, Any], root: Path = EVAL_DIR) -> Path:
    date = str(record.get("date") or (record.get("meta") or {}).get("date") or "0000-00-00")
    y, m = date[:4], date[5:7]
    return root / y / m / f"{record.get('race_id')}.json"


#: Au-delà de cet âge (en jours), une analyse jamais évaluée est jugée irrécupérable
#: (hippodrome inconnu au parsing LONAB, nom de texte au lieu du nom du prix…) : on
#: cesse de retélécharger son programme chaque nuit. Surcharge : HYPERION_EVAL_MAX_AGE_DAYS.
EVAL_MAX_AGE_DAYS = 14


def max_age_days() -> int:
    """Seuil d'abandon (jours), relu à chaque appel dans ``HYPERION_EVAL_MAX_AGE_DAYS``."""
    try:
        return max(0, int(os.environ.get("HYPERION_EVAL_MAX_AGE_DAYS", str(EVAL_MAX_AGE_DAYS))))
    except ValueError:
        return EVAL_MAX_AGE_DAYS


def too_old(record: Mapping[str, Any], today: dt.date | None = None, limit: int | None = None) -> bool:
    """True si l'enregistrement est trop vieux pour être évalué, ou sans date exploitable.

    Neuf analyses de septembre-octobre 2026 (hippodrome « inconnu », nom de texte) restaient
    « en attente » indéfiniment et retéléchargeaient leur programme PMU à chaque passage du
    soir. Au-delà du seuil, on cesse de les réessayer (log explicite côté CLI) ; un
    enregistrement sans date exploitable est abandonné d'emblée.
    """
    limit = max_age_days() if limit is None else limit
    date_s = str(record.get("date") or (record.get("meta") or {}).get("date") or "")
    try:
        date = dt.date.fromisoformat(date_s)
    except ValueError:
        return True
    today = today or dt.datetime.now(dt.UTC).date()
    return (today - date).days > limit


def fetch_official_results(
    records: Sequence[Mapping[str, Any]], session: Any, log=print,
    *, max_api_fetches: int | None = None, include_payments: bool = False,
) -> dict[str, dict[str, Any]]:
    """{race_id: {"result": OfficialResult, "numbers": [n1, n2, ...]}} pour les courses terminées.

    ``max_api_fetches`` (défaut : ``HYPERION_MAX_EVAL_FETCHES``, sinon 4) borne le nombre de
    programmes PMU téléchargés par passage. Les enregistrements sont traités du plus récent
    au plus ancien : si la file d'attente contient des courses anciennes jamais évaluables
    (hippodrome inconnu, programme introuvable), elles ne bloquent plus les courses récentes
    derrière elles — sans cette borne, chaque passage de l'évaluation du soir retéléchargeait
    des dizaines de programmes anciens pour rien (observé sur les files de septembre-octobre).
    Les courses non traitées sont simplement réessayées au passage suivant.
    """
    cap = max_api_fetches if max_api_fetches is not None else int(os.environ.get("HYPERION_MAX_EVAL_FETCHES", "4"))
    programmes: dict[str, Any] = {}
    tried: set[str] = set()  # programmes téléchargés OU en échec : la borne compte les deux
    out: dict[str, dict[str, Any]] = {}
    skipped_by_cap = 0
    for rec in sorted(records, key=lambda r: str(r.get("date") or (r.get("meta") or {}).get("date") or ""), reverse=True):
        meta = rec.get("meta") or {}
        date_s = str(rec.get("date") or meta.get("date") or "")
        try:
            date = dt.date.fromisoformat(date_s)
        except ValueError:
            continue
        if date_s not in programmes and cap >= 0 and len(tried) >= cap:
            skipped_by_cap += 1
            continue
        try:
            if date_s not in programmes:
                programmes[date_s] = fetch_json(f"{API_BASE}/{date:%d%m%Y}", session, 30.0, 3)
                tried.add(date_s)
        except Exception as exc:
            tried.add(date_s)
            log(f"  ! programme {date_s} indisponible : {exc}")
            continue
        found = resolve_race(programmes[date_s], meta.get("hippodrome"), meta.get("race_number"), meta.get("name"))
        if found is None:
            log(f"  ! {rec.get('race_id')} : course introuvable dans le programme PMU")
            continue
        reunion, course_no = found
        course = next(
            (c for r in programmes[date_s]["programme"]["reunions"] if r.get("numOfficiel") == reunion
             for c in r["courses"] if c.get("numOrdre") == course_no),
            None,
        )
        if not course or not course.get("isArriveeDefinitive") or not course.get("ordreArrivee"):
            log(f"  - {rec.get('race_id')} : arrivée non définitive ou absente côté PMU (réessai au prochain passage)")
            continue  # pas encore courue ou arrivée non définitive : on n'évalue pas
        numbers = [int(n) for group in course["ordreArrivee"] for n in group]
        ids = _numbers_to_ids(rec)
        payments = None
        payment_source = None
        if include_payments:
            try:
                # Les montants PMU français ne sont pas les dividendes LONAB.
                # On les conserve seulement pour diagnostic, jamais pour calculer
                # les FCFA du bilan.
                payments = fetch_json(
                    f"{API_BASE}/{date:%d%m%Y}/R{reunion}/C{course_no}/rapports-definitifs",
                    session, 30.0, 2,
                )
            except Exception as exc:
                log(f"  · rapports de paiement indisponibles pour {rec.get('race_id')} : {exc}")
            try:
                from hyperion.lonab_payments import fetch_lonab_payments
                declared = (meta.get("bet_type") or ((rec.get("conseiller_tickets") or {}).get("game_of_day")))
                lonab, source = fetch_lonab_payments(date, reunion, declared, session, course_no)
                if lonab:
                    payments, payment_source = lonab, source
            except Exception as exc:
                log(f"  · PDF LONAB indisponible pour {rec.get('race_id')} : {exc}")
        out[str(rec["race_id"])] = {
            "result": OfficialResult(
                race_id=str(rec["race_id"]), date=date,
                order=[ids.get(n, f"n{n}") for n in numbers], source="API PMU (programme)",
            ),
            "numbers": numbers,
            "payments": payments,
            # Le endpoint PMU permet de sonder les rapports, mais ses montants
            # ne sont pas ceux des publications LONAB/PMU'B/ECD. Ils restent
            # conservés pour diagnostic et ne sont pas utilisés comme gains
            # FCFA tant qu'une source LONAB explicite n'est pas fournie.
            "payment_source": payment_source or ("API PMU rapports-definitifs (non LONAB)" if payments else None),
        }
    if skipped_by_cap:
        log(
            f"  · borne {cap} programme(s) atteint(s) : {skipped_by_cap} enregistrement(s) plus anciens "
            f"non évalués à ce passage (réessai au prochain passage)"
        )
    return out


def evaluate_record(record: Mapping[str, Any], official: Mapping[str, Any]) -> dict[str, Any]:
    numbers: list[int] = official["numbers"]
    top5 = set(numbers[:5])
    dec = record.get("decision") or {}
    selection = [s.get("numero") for s in dec.get("selection", []) if s.get("numero") is not None]
    ranking = [r.get("numero") for r in record.get("classement") or []]
    odds = {
        s["number"]: (s.get("odds_latest") or s.get("odds_pdf"))
        for s in (record.get("marketwatch") or {}).get("signals", [])
        if s.get("number") is not None and (s.get("odds_latest") or s.get("odds_pdf"))
    }
    favourite = min(odds, key=odds.get) if odds else None
    good = len(top5 & set(selection)) if selection else None
    out: dict[str, Any] = {
        "race_id": record.get("race_id"), "date": record.get("date"),
        "course": (record.get("meta") or {}).get("name"),
        "type": "tendance" if record.get("provisoire") else "final",
        "apres_course": bool(record.get("apres_course")),
        "exclu_des_statistiques": bool(record.get("apres_course")),
        "arrivee_top5": numbers[:5],
        "systeme_gagnant_en_tete": bool(ranking and ranking[0] == numbers[0]),
        "systeme_gagnant_dans_top5": bool(numbers[0] in ranking[:5]),
        "favori_marche": favourite,
        "favori_marche_place": (numbers.index(favourite) + 1) if favourite in numbers else None,
        "conseiller_tickets": record.get("conseiller_tickets") or {},
    }
    if selection:
        crit = dec.get("criteres") or []
        out.update({
            "selection": selection, "bons_dans_top5": good, "gagnant_dans_selection": bool(numbers[0] in selection),
            "classe": dec.get("classe"),
            "attendu_bons": dec.get("nb_attendu_dans_top5"),
            "attendu_gagnant_inclus": dec.get("p_gagnant_dans_selection"),
            "attendu_au_moins_3": (dec.get("p_au_moins") or {}).get("3"),
            "au_moins_3_reel": bool(good is not None and good >= 3),
            "criteres_respectes": bool(crit) and all(c.get("respecte") for c in crit),
        })
    payments = official.get("payments")
    if official.get("payment_source") and not str(official.get("payment_source")).startswith("LONAB"):
        payments = None
    if record.get("tendance"):
        out["tendance"] = noter_tendance(record["tendance"], numbers)
    out["tickets"] = evaluate_tickets(record, numbers, payments)
    return out


def save_evaluation(ev: Mapping[str, Any], record: Mapping[str, Any], root: Path = EVAL_DIR) -> Path:
    path = eval_path(record, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": "1.0", **dict(ev)}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_evaluations(root: Path = EVAL_DIR) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(root).rglob("*.json"))] if Path(root).exists() else []


def cumulative(evs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    valides = [e for e in evs if not e.get("exclu_des_statistiques")]
    eligible = [e for e in valides if e.get("type") != "tendance"]
    tendances = [e for e in valides if e.get("type") == "tendance"] + [e["tendance"] for e in evs if e.get("tendance")]
    tendances = [t for t in tendances if "selection" in t]
    with_dec = [e for e in eligible if "selection" in e]
    def avg(key, rows):
        vals = [e[key] for e in rows if e.get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else None
    return {
        "courses": len(eligible), "courses_avec_decision": len(with_dec),
        "bons_reels": avg("bons_dans_top5", with_dec), "bons_attendus": avg("attendu_bons", with_dec),
        "gagnant_inclus_reel": avg("gagnant_dans_selection", with_dec),
        "gagnant_inclus_attendu": avg("attendu_gagnant_inclus", with_dec),
        "au_moins_3_reel": avg("au_moins_3_reel", with_dec), "au_moins_3_attendu": avg("attendu_au_moins_3", with_dec),
        "systeme_en_tete": avg("systeme_gagnant_en_tete", eligible),
        "dans_criteres": sum(1 for e in with_dec if e.get("criteres_respectes")),
        "tendance": {
            "courses": len(tendances), "bons_reels": avg("bons_dans_top5", tendances),
            "gagnant_inclus_reel": avg("gagnant_dans_selection", tendances),
        },
    }


def _num(n: Any) -> str:
    return f"n°{n}"


def render_evening(ev: Mapping[str, Any], cum: Mapping[str, Any]) -> str:
    lines = [f"RÉSULTAT — {ev.get('course') or ev.get('race_id')}",
             "Arrivée : " + " · ".join(_num(n) for n in ev["arrivee_top5"])]
    nom = "Tendance du matin (pas de final publié)" if ev.get("type") == "tendance" else "Pronostic final"
    lines.append(f"Version notée : {nom}")
    if ev.get("exclu_des_statistiques"):
        lines.append("⚠ Analyse réalisée après le départ : résultat rattrapé, exclu des statistiques.")
    if "selection" in ev:
        lines.append(
            f"Ta sélection ({', '.join(_num(n) for n in ev['selection'])}) : {ev['bons_dans_top5']} bons sur 5 "
            f"(attendu {ev['attendu_bons']:.1f}) · gagnant {'inclus' if ev['gagnant_dans_selection'] else 'absent'}"
        )
    if ev.get("favori_marche_place"):
        lines.append(f"Favori du marché {_num(ev['favori_marche'])} : arrivé {ev['favori_marche_place']}ᵉ")
    lines.append("Système : gagnant " + ("en tête" if ev["systeme_gagnant_en_tete"] else "dans le top 5" if ev["systeme_gagnant_dans_top5"] else "hors top 5"))
    matin = ev.get("tendance") or {}
    if "selection" in matin:
        lines.append(
            f"Tendance du matin ({', '.join(_num(n) for n in matin['selection'])}) : {matin['bons_dans_top5']} bons sur 5 "
            f"· gagnant {'inclus' if matin['gagnant_dans_selection'] else 'absent'}"
        )
    tickets = ev.get("tickets") or {}
    if tickets:
        advice = ev.get("conseiller_tickets") or {}
        lines += ["", f"Décision ticket : {advice.get('status', 'indéterminé')} — {advice.get('reason', '')}"]
    if tickets.get("options"):
        lines.append("Ticket final évalué :")
        for ticket in tickets["options"]:
            if ticket.get("gain_brut_fcfa") is None:
                financier = "gain officiel indisponible"
            else:
                financier = f"gain {ticket['gain_brut_fcfa']} FCFA · net {ticket['net_fcfa']} FCFA"
                if ticket.get("rentable") is not None:
                    financier += " · rentable" if ticket["rentable"] else " · non rentable"
            resultat = "gagnant" if ticket.get("gagnant") else "perdant"
            lines.append(
                f"  · {ticket.get('label') or ticket.get('jeu')} — {resultat} · "
                f"mise {ticket.get('mise_fcfa', 0)} FCFA · {financier}"
            )
        total_gain = tickets.get("gain_brut_fcfa")
        if total_gain is None:
            lines.append(f"  Total engagé : {tickets.get('mise_totale_fcfa', 0)} FCFA · paiement officiel indisponible")
        else:
            lines.append(
                f"  Total engagé : {tickets.get('mise_totale_fcfa', 0)} FCFA · "
                f"gains {total_gain} FCFA · net {tickets.get('net_fcfa')} FCFA"
            )
    elif tickets:
        lines.append(f"  Aucune mise engagée ; statut financier : {tickets.get('statut', 'indisponible')}")
    if cum.get("courses_avec_decision"):
        lines += ["", f"Cumul des finaux ({cum['courses_avec_decision']} course(s) avec décision) :",
                  f"  bons chevaux {cum['bons_reels']:.2f}/5 réel contre {cum['bons_attendus']:.2f} attendu",
                  f"  gagnant inclus {cum['gagnant_inclus_reel'] * 100:.0f} % réel contre {cum['gagnant_inclus_attendu'] * 100:.0f} % attendu"]
        if cum["courses_avec_decision"] < 30:
            lines.append("  (trop peu de courses : à lire comme une tendance, pas comme une preuve)")
    matin = cum.get("tendance") or {}
    if matin.get("courses"):
        lines += ["", f"Cumul des tendances du matin ({matin['courses']} course(s)) :",
                  f"  bons chevaux {matin['bons_reels']:.2f}/5 · gagnant inclus {matin['gagnant_inclus_reel'] * 100:.0f} %"]
    return "\n".join(lines)


__all__ = ["fetch_official_results", "evaluate_record", "save_evaluation", "load_evaluations", "cumulative", "render_evening", "is_analysis", "eval_path", "max_age_days", "too_old"]
