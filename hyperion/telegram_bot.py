"""Commandes Telegram en lecture seule pour MEGASUS V1.

Ce module ne modifie ni le moteur Hyperion ni les rapports. Il expose les
rapports déjà stockés et le recensement du jour à un chat Telegram autorisé.
Le déclenchement d'une nouvelle analyse est volontairement hors périmètre de
cette première version.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any, Callable

import requests

from hyperion.config import ROOT, Settings
from hyperion.intermediate_schedule import render_schedule_messages
from hyperion.storage import JsonStore

MAX_TELEGRAM_LENGTH = 3900
_RACE_TOKEN = re.compile(r"(?:^|\s)(r\d+c\d+)(?:\s|$)", re.IGNORECASE)


def split_telegram(text: str, limit: int = MAX_TELEGRAM_LENGTH) -> list[str]:
    """Découpe un texte sans dépasser la limite pratique de Telegram."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current: list[str] = []
    size = 0
    for paragraph in text.split("\n\n"):
        addition = len(paragraph) + (2 if current else 0)
        if current and size + addition > limit:
            parts.append("\n\n".join(current))
            current, size = [], 0
        if len(paragraph) > limit:
            if current:
                parts.append("\n\n".join(current))
                current, size = [], 0
            parts.extend(paragraph[i : i + limit] for i in range(0, len(paragraph), limit))
        else:
            current.append(paragraph)
            size += addition
    if current:
        parts.append("\n\n".join(current))
    return parts or [""]


def allowed_chat_ids(raw: str | None = None) -> frozenset[str]:
    """Lit la liste blanche ``HYPERION_TELEGRAM_ALLOWED_CHAT_IDS``."""
    value = raw if raw is not None else os.environ.get("HYPERION_TELEGRAM_ALLOWED_CHAT_IDS", "")
    return frozenset(item.strip() for item in value.split(",") if item.strip())


def _today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def _schedule_path(date: dt.date) -> Path:
    return ROOT / "data" / "schedules" / f"{date.isoformat()}.json"


def _race_label(record: dict[str, Any]) -> str:
    meta = record.get("meta") or {}
    name = meta.get("name") or meta.get("hippodrome") or "course"
    return f"{name} · {record.get('race_id', 'identifiant inconnu')}"


def _ticket_numbers(value: Any) -> list[str]:
    """Normalise une liste de numéros ou d'objets cheval pour Telegram."""
    numbers: list[str] = []
    for item in value or []:
        if isinstance(item, dict) and item.get("number") is not None:
            numbers.append(str(item["number"]))
        elif item is not None:
            numbers.append(str(item))
    return numbers


def _report_summary(record: dict[str, Any]) -> str:
    ranking = record.get("classement") or []
    top = [str(row.get("numero")) for row in ranking[:5] if row.get("numero") is not None]
    ticket = record.get("conseiller_tickets") or {}
    lines = [
        f"🏇 {_race_label(record)}",
        f"Date : {record.get('date', 'inconnue')}",
    ]
    if top:
        lines.append("Top 5 Hyperion : " + " — ".join(top))
    bases = _ticket_numbers(ticket.get("bases"))
    complements = _ticket_numbers(ticket.get("complements"))
    if bases:
        lines.append("Bases : " + ", ".join(bases))
    if complements:
        lines.append("Compléments : " + ", ".join(complements))
    confidence = record.get("confiance") or {}
    if confidence.get("level"):
        lines.append(f"Confiance : {confidence['level']}")
    if record.get("provisoire"):
        lines.append("Statut : analyse provisoire")
    lines.append("⚠️ Aucune combinaison ne garantit un gain. Aucune mise réelle n'est déclenchée.")
    return "\n".join(lines)


class TelegramCommandService:
    """Interprète une commande et renvoie des messages sans lancer d'analyse."""

    def __init__(
        self,
        root: Path = ROOT,
        settings: Settings | None = None,
        authorized_chat_ids: frozenset[str] | None = None,
    ) -> None:
        self.root = Path(root)
        self.settings = settings or Settings()
        self.authorized_chat_ids = authorized_chat_ids or allowed_chat_ids()

    def _authorized(self, chat_id: str | int) -> bool:
        return not self.authorized_chat_ids or str(chat_id) in self.authorized_chat_ids

    def _help(self) -> str:
        return (
            "🤖 MEGASUS — commandes disponibles\n\n"
            "/aujourd_hui — recensement des courses du jour\n"
            "/recensement [AAAA-MM-JJ] — tableau d'une date\n"
            "/rapport [R1C3] — dernier rapport ou rapport d'une course\n"
            "/statut — état local du bot et dernier rapport\n"
            "/aide — afficher cette aide\n\n"
            "La commande /analyse sera ajoutée séparément après validation."
        )

    def _schedule(self, raw_date: str | None) -> list[str]:
        date = dt.date.fromisoformat(raw_date) if raw_date else _today()
        path = _schedule_path(date) if self.root == ROOT else self.root / "data" / "schedules" / f"{date}.json"
        if not path.exists():
            return [f"Aucun recensement disponible pour le {date.isoformat()}."]
        payload = json.loads(path.read_text(encoding="utf-8"))
        return render_schedule_messages(payload)

    def _report(self, query: str | None) -> list[str]:
        records = JsonStore(runs_dir=self.root / "data" / "runs").all_records()
        if query:
            token = query.lower().replace("-", "")
            records = [
                record
                for record in records
                if token in str(record.get("race_id", "")).lower().replace("-", "")
                or token in str((record.get("meta") or {}).get("name", "")).lower()
            ]
        if not records:
            return ["Aucun rapport correspondant n'a été trouvé dans data/runs."]
        record = records[-1]
        return [_report_summary(record)]

    def _status(self) -> list[str]:
        records = JsonStore(runs_dir=self.root / "data" / "runs").all_records()
        latest = records[-1] if records else None
        return [
            "🟢 Bot MEGASUS prêt (commandes en lecture seule).",
            f"Rapports stockés : {len(records)}",
            f"Dernier rapport : {_race_label(latest) if latest else 'aucun'}",
            "Aucune analyse ni mise réelle n'est déclenchée par cette version.",
        ]

    def handle(self, chat_id: str | int, text: str) -> list[str]:
        if not self._authorized(chat_id):
            return []
        raw = text.strip()
        if not raw.startswith("/"):
            return ["Commande inconnue. Envoyez /aide pour voir les commandes disponibles."]
        command, *args = raw.split()
        command = command.split("@", 1)[0].lower()
        try:
            if command in {"/aide", "/help", "/start"}:
                result = [self._help()]
            elif command in {"/aujourd_hui", "/today", "/recensement"}:
                result = self._schedule(args[0] if args and command == "/recensement" else None)
            elif command == "/rapport":
                result = self._report(args[0] if args else None)
            elif command == "/statut":
                result = self._status()
            else:
                result = ["Commande inconnue. Envoyez /aide pour voir les commandes disponibles."]
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            result = [f"Impossible de traiter la commande : {exc}"]
        return [part for message in result for part in split_telegram(message)]


class TelegramPollingBot:
    """Boucle ``getUpdates`` minimale, destinée à un hébergement persistant."""

    def __init__(self, service: TelegramCommandService, token: str | None = None) -> None:
        self.service = service
        self.token = token or service.settings.telegram_token
        if not self.token:
            raise ValueError("HYPERION_TELEGRAM_TOKEN est requis")
        self.base_url = f"https://api.telegram.org/bot{self.token}"

    def send(self, chat_id: str | int, text: str) -> None:
        for part in split_telegram(text):
            response = requests.post(
                f"{self.base_url}/sendMessage",
                json={"chat_id": chat_id, "text": part, "disable_web_page_preview": True},
                timeout=20,
            )
            response.raise_for_status()

    def process_update(self, update: dict[str, Any]) -> list[str]:
        message = update.get("message") or update.get("edited_message") or {}
        chat = message.get("chat") or {}
        text = message.get("text")
        if text is None or "id" not in chat:
            return []
        replies = self.service.handle(chat["id"], text)
        for reply in replies:
            self.send(chat["id"], reply)
        return replies

    def run_forever(self, poll_timeout: int = 25, stop: Callable[[], bool] | None = None) -> None:
        offset: int | None = None
        while not (stop and stop()):
            params: dict[str, Any] = {"timeout": poll_timeout, "allowed_updates": ["message"]}
            if offset is not None:
                params["offset"] = offset
            response = requests.get(f"{self.base_url}/getUpdates", params=params, timeout=poll_timeout + 10)
            response.raise_for_status()
            for update in response.json().get("result", []):
                offset = int(update["update_id"]) + 1
                self.process_update(update)


__all__ = ["TelegramCommandService", "TelegramPollingBot", "allowed_chat_ids", "split_telegram"]
