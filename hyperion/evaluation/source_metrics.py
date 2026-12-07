"""Mesure historique séparée des sources externes et des deux références internes.

Une source absente ou marquée ``usable: false`` n'est pas un pronostic faux :
elle est comptée comme indisponible, jamais comme une défaite. Le score de
confiance est un indicateur de suivi, pas un poids appliqué automatiquement au
ticket.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence


PRIOR_COUNT = 10


def _bucket() -> dict[str, Any]:
    return {
        "courses": 0,
        "top1": 0,
        "top5": 0,
        "rang_moyen_gagnant": None,
        "taux_top1_pct": None,
        "taux_top5_pct": None,
        "score_prudent_pct": None,
        "niveau": "insuffisant",
    }


def _finish(bucket: dict[str, Any], ranks: list[int]) -> dict[str, Any]:
    n = bucket["courses"]
    if n:
        bucket["taux_top1_pct"] = round(bucket["top1"] / n * 100, 2)
        bucket["taux_top5_pct"] = round(bucket["top5"] / n * 100, 2)
        bucket["score_prudent_pct"] = round(
            (bucket["top5"] + PRIOR_COUNT * 0.5) / (n + PRIOR_COUNT) * 100, 2
        )
        bucket["rang_moyen_gagnant"] = round(sum(ranks) / len(ranks), 2) if ranks else None
    bucket["niveau"] = (
        "insuffisant" if n < 10 else
        "indicatif" if n < 30 else
        "suivi" if bucket["score_prudent_pct"] is not None and bucket["score_prudent_pct"] >= 50 else
        "faible"
    )
    return bucket


def _ranking_ids(record: Mapping[str, Any]) -> tuple[dict[int, str], list[str], list[str]]:
    number_to_id: dict[int, str] = {}
    for signal in (record.get("marketwatch") or {}).get("signals", []):
        if signal.get("number") is not None and signal.get("horse_id"):
            number_to_id[int(signal["number"])] = str(signal["horse_id"])
    for row in record.get("classement") or []:
        if row.get("numero") is not None and row.get("horse_id"):
            number_to_id.setdefault(int(row["numero"]), str(row["horse_id"]))
    internal = [str(row["horse_id"]) for row in record.get("classement") or [] if row.get("horse_id")]
    signals = [s for s in (record.get("marketwatch") or {}).get("signals", []) if s.get("horse_id")]
    market = [str(s["horse_id"]) for s in sorted(
        signals,
        key=lambda s: float(s.get("odds_latest") or s.get("odds_pdf") or 10**9),
    )]
    return number_to_id, internal, market


def _result_ids(record: Mapping[str, Any], evaluation: Mapping[str, Any]) -> list[str]:
    number_to_id, _, _ = _ranking_ids(record)
    return [number_to_id[n] for n in evaluation.get("arrivee_top5", []) if int(n) in number_to_id]


def _measure(bucket: dict[str, Any], ranking: Sequence[str], arrival: Sequence[str], ranks: list[int]) -> None:
    if not ranking or not arrival:
        return
    bucket["courses"] += 1
    winner = arrival[0]
    if ranking[0] == winner:
        bucket["top1"] += 1
    if winner in ranking[:5]:
        bucket["top5"] += 1
    try:
        ranks.append(list(ranking).index(winner) + 1)
    except ValueError:
        pass


def summarize_source_quality(
    records: Sequence[Mapping[str, Any]],
    evaluations: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare chaque source exploitable, le marché et le système interne."""
    by_id = {str(e.get("race_id")): e for e in evaluations if not e.get("exclu_des_statistiques")}
    source: dict[str, dict[str, Any]] = defaultdict(_bucket)
    source_ranks: dict[str, list[int]] = defaultdict(list)
    benchmark = {"marché": _bucket(), "hyperion": _bucket()}
    benchmark_ranks: dict[str, list[int]] = defaultdict(list)
    availability: dict[str, dict[str, int]] = defaultdict(lambda: {"observées": 0, "exploitables": 0})

    for record in records:
        evaluation = by_id.get(str(record.get("race_id")))
        if not evaluation:
            continue
        arrival = _result_ids(record, evaluation)
        if not arrival:
            continue
        _, internal, market = _ranking_ids(record)
        _measure(benchmark["hyperion"], internal, arrival, benchmark_ranks["hyperion"])
        _measure(benchmark["marché"], market, arrival, benchmark_ranks["marché"])
        for raw in (record.get("externalconsensus") or {}).get("picks", []):
            name = str(raw.get("source") or "inconnue")
            availability[name]["observées"] += 1
            if not raw.get("usable") or not raw.get("ranking"):
                continue
            availability[name]["exploitables"] += 1
            _measure(source[name], [str(x) for x in raw["ranking"]], arrival, source_ranks[name])

    for name, bucket in source.items():
        _finish(bucket, source_ranks[name])
        bucket["disponibilite_pct"] = round(
            availability[name]["exploitables"] / availability[name]["observées"] * 100,
            2,
        ) if availability[name]["observées"] else None
        bucket["sources_observees"] = availability[name]["observées"]
        bucket["sources_indisponibles"] = availability[name]["observées"] - availability[name]["exploitables"]
        bucket["poids_recommande"] = 0.0  # réservé à une future validation out-of-sample

    for name, bucket in benchmark.items():
        _finish(bucket, benchmark_ranks[name])

    ranked = sorted(source, key=lambda name: (
        source[name]["score_prudent_pct"] is None,
        -(source[name]["score_prudent_pct"] or 0),
        name,
    ))
    return {
        "schema_version": "1.0",
        "courses_evaluees": len(by_id),
        "prior_lissage": {"courses": PRIOR_COUNT, "taux_top5": 0.5},
        "classement": [{"source": name, **source[name]} for name in ranked],
        "references": benchmark,
        "regle": "Les sources indisponibles sont exclues des taux de réussite ; aucun poids automatique de ticket n'est activé.",
    }


def load_json_dir(root: Path) -> list[dict[str, Any]]:
    import json
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(root.rglob("*.json"))]


__all__ = ["summarize_source_quality", "load_json_dir"]
