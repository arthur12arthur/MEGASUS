from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_schemas_versionnes_et_references_existantes() -> None:
    run = json.loads((ROOT / "schemas" / "run.schema.json").read_text())
    decision = json.loads((ROOT / "schemas" / "decision.schema.json").read_text())
    evaluation = json.loads((ROOT / "schemas" / "evaluation.schema.json").read_text())
    assert run["properties"]["schema_version"]["const"] == "1.0"
    assert decision["properties"]["status"]["enum"] == ["jouer", "abstention", "indéterminé"]
    assert evaluation["properties"]["tickets"]["properties"]["net_fcfa"]["type"] == ["integer", "null"]
    assert (ROOT / "schemas" / "decision.schema.json").exists()
