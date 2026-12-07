from __future__ import annotations

import json
from pathlib import Path

from hyperion.evaluation.metrics import summarize


FIXTURES = Path(__file__).parent / "fixtures" / "lonab"


def evaluation(status: str, game: str, gain: int | None, net: int | None, winner: bool = True) -> dict:
    ticket = {
        "jeu": game, "mise_fcfa": 500, "gagnant": winner,
        "gain_brut_fcfa": gain, "net_fcfa": net,
        "rentable": None if net is None else net > 0,
    }
    return {
        "race_id": f"R-{status}-{game}",
        "conseiller_tickets": {"status": status},
        "tickets": {"options": [ticket]},
    }


def test_metrics_separent_paiement_indisponible_et_roi() -> None:
    report = summarize([
        evaluation("jouer", "4+1", 1200, 700),
        evaluation("jouer", "4+1", None, None),
        evaluation("abstention", "Trio ECD", 0, -500, False),
    ])
    global_ = report["global"]
    assert global_["tickets"] == 3
    assert global_["mise_fcfa"] == 1500
    assert global_["gains_fcfa"] == 1200
    assert global_["net_fcfa"] == 200
    assert global_["mise_avec_paiement_fcfa"] == 1000
    assert global_["roi_pct"] == 20.0
    assert global_["paiements_indisponibles"] == 1
    assert report["par_decision"]["abstention"]["tickets"] == 1
    assert report["par_jeu"]["4+1"]["tickets"] == 2


def test_fixture_lonab_contient_source_reunion_et_paiements() -> None:
    for path in FIXTURES.glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["source"].startswith("LONAB")
        assert isinstance(payload["reunion"], int)
        assert payload["payments"]
        assert all("payout_fcfa" in row for row in payload["payments"])
