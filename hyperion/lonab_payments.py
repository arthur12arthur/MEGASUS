"""Récupération prudente des paiements publiés officiellement par la LONAB."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
from typing import Any

import requests

BASE = "https://lonab.bf/sites/default/files/{year}-{month:02d}/"

def _money(value: str) -> int:
    digits = re.sub(r"\D", "", value)
    return int(digits or "0")

def _text(pdf: bytes) -> str:
    return subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout.decode("utf-8", "replace")

def _nums(raw: str) -> str:
    return "-".join(re.findall(r"\d+", raw))

def parse_pmub(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    patterns = (("4+1", "ordre", r"ORDRE\s*:\s*([\d ]+?)\s{2,}\d+"),
                ("4+1", "désordre", r"DESORDRE\s*:\s*([\d ]+?)\s{2,}\d+"),
                ("4+1", "bonus", r"BONUS\s*:\s*([\d ]+?)\s{2,}\d+"),
                ("Couplé PMU'B", "gagnant", r"GAGNANT\s*:\s*([\d ]+?)\s{2,}\d+"),
                ("Couplé PMU'B", "placé", r"PLACE A\s*:\s*([\d ]+?)\s{2,}\d+") )
    for game, category, pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            out.append({"game": game, "category": category, "payout_fcfa": _money(match.group(1))})
    # Le PDF PMU'B donne une arrivée unique : les rapports sans combinaison
    # s'appliquent à la combinaison officielle, ce que _same_combination accepte.
    arrival = re.search(r"ARR\s*:\s*([\d -]+)", text, re.I)
    for row in out:
        row["combination"] = _nums(arrival.group(1)) if arrival else "ARRIVEE"
    return out

def parse_ecd(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    blocks = re.split(r"(?=^\s*\d+(?:ère|ième)[ \t]+)", text, flags=re.I | re.M)
    for index, block in enumerate(blocks):
        # Le PDF place parfois les colonnes GAGNANT/JUM avant la cellule
        # d'arrivée de la première course de la page.
        content = (blocks[index - 1] + block) if index == 1 else block
        header = re.search(r"^\s*\d+(?:ère|ième)[ \t]+([\d -]+)", content, re.I | re.M)
        if not header:
            continue
        arrival = _nums(header.group(1))
        course_match = re.search(r"^\s*(\d+)(?:ère|ième)", content, re.I | re.M)
        course_no = int(course_match.group(1)) if course_match else None
        m = re.search(r"JUM\s+GAGNANT\s+([\d -]+?)\s{2,}([\d ]+?)\s{2,}\d+", content, re.I)
        if m:
            out.append({"game": "Jumelé ECD", "category": "gagnant", "combination": _nums(m.group(1)), "payout_fcfa": _money(m.group(2)), "course_no": course_no})
        for m in re.finditer(r"(?:JUMELE\s+PLACE|PLACE)\s+([\d -]+?)\s{2,}([\d ]+?)\s{2,}\d+", content, re.I):
            amount = _money(m.group(2))
            if amount:
                out.append({"game": "Jumelé ECD", "category": "placé", "combination": _nums(m.group(1)), "payout_fcfa": amount, "course_no": course_no})
        m = re.search(r"TRIO\s+Arriv(?:ee|ée)\s+([\d ]+?)\s{2,}\d+", content, re.I)
        if m:
            out.append({"game": "Trio ECD", "category": "trio", "combination": arrival, "payout_fcfa": _money(m.group(1)), "course_no": course_no})
    return out

def fetch_lonab_payments(date: dt.date, meeting: int | None, game: str | None, session: Any = None, course_no: int | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """Retourne des paiements LONAB, ou une absence explicite si non publié."""
    session = session or requests.Session()
    if game in {"4+1", "Tiercé", "Quarté", "Couplé PMU'B"}:
        url = BASE.format(year=date.year, month=date.month) + f"Res41_{date:%d_%m_%Y}.pdf"
        response = session.get(url, timeout=30)
        if response.ok:
            return parse_pmub(_text(response.content)), f"LONAB PMU'B PDF {url}"
    if meeting:
        url = BASE.format(year=date.year, month=date.month) + f"ECD_{date:%d-%m-%Y}_R{meeting}.pdf"
        response = session.get(url, timeout=30)
        if response.ok:
            rows = parse_ecd(_text(response.content))
            if course_no is not None:
                rows = [row for row in rows if row.get("course_no") == course_no]
            return rows, f"LONAB ECD PDF {url}"
    return [], None

__all__ = ["fetch_lonab_payments", "parse_pmub", "parse_ecd"]
