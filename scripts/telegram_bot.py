#!/usr/bin/env python3
"""Lance le bot Telegram MEGASUS en polling.

Usage : HYPERION_TELEGRAM_ALLOWED_CHAT_IDS=123 python scripts/telegram_bot.py
"""
from __future__ import annotations

import os

from hyperion.telegram_bot import TelegramCommandService, TelegramPollingBot, allowed_chat_ids


def main() -> int:
    service = TelegramCommandService(authorized_chat_ids=allowed_chat_ids())
    bot = TelegramPollingBot(service)
    timeout = int(os.environ.get("HYPERION_TELEGRAM_POLL_TIMEOUT", "25"))
    print("Bot Telegram MEGASUS démarré en lecture seule.", flush=True)
    bot.run_forever(poll_timeout=timeout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
