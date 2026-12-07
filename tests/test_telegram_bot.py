from __future__ import annotations

import json
from pathlib import Path

from hyperion.telegram_bot import TelegramCommandService, split_telegram


def make_service(tmp_path: Path, allowed=frozenset({"42"})) -> TelegramCommandService:
    (tmp_path / "data" / "schedules").mkdir(parents=True)
    (tmp_path / "data" / "runs" / "2026" / "12" / "07").mkdir(parents=True)
    return TelegramCommandService(root=tmp_path, authorized_chat_ids=allowed)


def test_unknown_or_unauthorized_commands_are_safe(tmp_path: Path):
    service = make_service(tmp_path)
    assert service.handle("99", "/statut") == []
    assert "Commande inconnue" in service.handle("42", "/inconnue")[0]


def test_help_and_status_are_read_only(tmp_path: Path):
    service = make_service(tmp_path)
    assert "/rapport" in service.handle("42", "/aide")[0]
    status = "\n".join(service.handle("42", "/statut"))
    assert "lecture seule" in status
    assert "Aucune analyse" in status


def test_recensement_reads_requested_date(tmp_path: Path):
    service = make_service(tmp_path)
    schedule = {
        "date": "2026-12-07",
        "courses": [{
            "race": "R1C3",
            "hippodrome": "Vincennes",
            "start_time": "2026-12-07T14:00:00+00:00",
            "is_reference": False,
        }],
    }
    path = tmp_path / "data" / "schedules" / "2026-12-07.json"
    path.write_text(json.dumps(schedule), encoding="utf-8")
    answer = "\n".join(service.handle("42", "/recensement 2026-12-07"))
    assert "R1C3" in answer
    assert "lancement optimal" in answer


def test_report_can_be_found_by_race_token(tmp_path: Path):
    service = make_service(tmp_path)
    record = {
        "race_id": "20261207-vincennes-r1c3",
        "date": "2026-12-07",
        "meta": {"name": "Prix Exemple", "hippodrome": "Vincennes"},
        "classement": [{"rang": 1, "numero": 7}, {"rang": 2, "numero": 4}],
        "confiance": {"level": "moyenne"},
        "conseiller_tickets": {"bases": [7], "complements": [4]},
    }
    path = tmp_path / "data" / "runs" / "2026" / "12" / "07" / "report.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    answer = "\n".join(service.handle("42", "/rapport R1C3"))
    assert "Prix Exemple" in answer
    assert "Top 5 Hyperion : 7 — 4" in answer
    assert "Aucune combinaison" in answer


def test_split_telegram_obeys_limit():
    parts = split_telegram("x" * 8100, limit=3900)
    assert len(parts) == 3
    assert all(len(part) <= 3900 for part in parts)
