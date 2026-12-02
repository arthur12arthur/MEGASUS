"""Cohérence documentation ↔ comportement : le README et ARCHITECTURE doivent
documenter ce que le code produit réellement (revue 2026-12 : la doc listait
encore « Compétitivité », « Signaux annexes », « Confiance » comme messages)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_les_cinq_messages_documentes_sont_ceux_produits(simple_race):
    """Les 5 messages de livraison listés dans le README et dans
    ARCHITECTURE §1.12 sont exactement ceux que le pipeline construit."""
    from hyperion.config import Settings
    from hyperion.pipeline import run_pipeline

    titres = list(run_pipeline(simple_race, Settings()).blocks.keys())
    assert len(titres) == 5
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    archi = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    for titre in titres:
        assert titre in readme, f"README : message « {titre} » non documenté"
        assert titre in archi, f"ARCHITECTURE : message « {titre} » non documenté"