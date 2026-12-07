from __future__ import annotations

from hyperion.evaluation.source_metrics import summarize_source_quality


def run(race_id: str, source_ranking: list[str], usable: bool = True) -> dict:
    return {
        "race_id": race_id,
        "classement": [
            {"rang": 1, "numero": 1, "horse_id": "h1"},
            {"rang": 2, "numero": 2, "horse_id": "h2"},
            {"rang": 3, "numero": 3, "horse_id": "h3"},
            {"rang": 4, "numero": 4, "horse_id": "h4"},
            {"rang": 5, "numero": 5, "horse_id": "h5"},
        ],
        "marketwatch": {"signals": [
            {"number": 1, "horse_id": "h1", "odds_latest": 2.0},
            {"number": 2, "horse_id": "h2", "odds_latest": 3.0},
            {"number": 3, "horse_id": "h3", "odds_latest": 4.0},
            {"number": 4, "horse_id": "h4", "odds_latest": 5.0},
            {"number": 5, "horse_id": "h5", "odds_latest": 6.0},
        ]},
        "externalconsensus": {"picks": [{
            "source": "Source A", "ranking": source_ranking, "usable": usable,
        }]},
    }


def test_sources_indisponibles_non_comptees_comme_des_defaites() -> None:
    records = [run("r1", ["h1", "h2", "h3", "h4", "h5"]), run("r2", [], False)]
    evaluations = [
        {"race_id": "r1", "arrivee_top5": [1, 2, 3, 4, 5]},
        {"race_id": "r2", "arrivee_top5": [1, 2, 3, 4, 5]},
    ]
    report = summarize_source_quality(records, evaluations)
    row = report["classement"][0]
    assert row["courses"] == 1
    assert row["top5"] == 1
    assert row["sources_observees"] == 2
    assert row["sources_indisponibles"] == 1
    assert row["poids_recommande"] == 0.0


def test_references_marche_et_hyperion_sont_rapportees() -> None:
    report = summarize_source_quality(
        [run("r1", ["h2", "h3", "h4", "h5", "h1"])],
        [{"race_id": "r1", "arrivee_top5": [1, 2, 3, 4, 5]}],
    )
    assert report["references"]["marché"]["top1"] == 1
    assert report["references"]["hyperion"]["top5"] == 1
    assert report["classement"][0]["niveau"] == "insuffisant"
