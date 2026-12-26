import pytest

from hyperion.visuel import creer, visible


def fiche(status="jouer", **extra):
    chevaux = [{"numero": n, "cheval": f"CHEVAL {n}"} for n in range(1, 9)]
    return {"race_id": "20990101-x-r1c1", "date": "2099-01-01", "stored_at": "2099-01-01T10:00:00+00:00",
            "meta": {"name": "Prix X", "hippodrome": "X", "start_time": "2099-01-01T12:00:00+00:00"},
            "decision": {"selection": chevaux[:5], "classe": "lisible"}, "classement": chevaux,
            "conseiller_tickets": {"status": status}, **extra}


@pytest.mark.parametrize("record,principale,attendu", [
    (fiche(), False, True), (fiche("abstention"), False, False), (fiche("abstention"), True, True),
    (fiche(provisoire=True), True, True), (fiche(provisoire=True), False, False), (fiche(apres_course=True), True, False),
])
def test_courses_concernees(record, principale, attendu):
    assert visible(record, principale) is attendu


def test_image_png():
    assert creer(fiche("abstention")).startswith(b"\x89PNG")


def test_envoi_photo(monkeypatch):
    import requests

    from hyperion.config import Settings
    from hyperion.delivery import Delivery

    vu = {}
    monkeypatch.setattr(requests, "post", lambda url, **k: vu.update(url=url, **k) or type("R", (), {"status_code": 200}))
    s = Settings()
    object.__setattr__(s, "dry_run", False)
    object.__setattr__(s, "telegram_bot_token", "t")
    object.__setattr__(s, "telegram_chat_id", "c")
    assert Delivery(s).send_photo(b"png").ok
    assert vu["url"].endswith("/sendPhoto") and vu["files"]["photo"][1] == b"png"
