"""Bilan financier : lecture des rapports LONAB et calcul des tickets."""
from hyperion.evaluation.bilan import jouer, lire_rapport

QUARTE = """QUARTE DU JEUDI 24/12/2026
ARR : 7 - 12 - 4 - 3 NPO :00 NP: 00
ORDRE : 1 632 500 40
DESORDRE : 68 000 1 434
GAGNANT : 41 500 439
PLACE A : 10 000 896
PLACE B : 7 000 1 274
PLACE C : 7 000 1 231
"""


def test_lire_rapport_quarte():
    r = lire_rapport(QUARTE)
    assert r["jeu"] == "Quarté"
    assert r["arrivee"] == [7, 12, 4, 3]
    assert r["gains"]["DESORDRE"] == 68000
    assert r["gains"]["PLACE B"] == 7000


def test_gain_et_perte():
    r = lire_rapport(QUARTE)
    gagne = jouer([7, 12, 4, 3, 9], r["arrivee"], "Quarté", 0, r)
    assert (gagne["mise"], gagne["gain"]) == (1000, 68000)
    perdu = jouer([1, 2, 5, 6, 8], r["arrivee"], "Quarté", 0, r)
    assert perdu["gain"] == 0


def test_sans_rapport_le_gain_reste_inconnu():
    assert jouer([7, 12, 4, 3, 9], [7, 12, 4, 3], "Tiercé", 0)["gain"] is None


def test_tierce_place_c_brouille_par_le_tampon():
    texte = """TIERCE DU SAMEDI        12/12/2026
      ARR : 14 - 11 - 15 NPO:00 NP:00
         PLACE B :    1 500            2 665
         PLACE C
   PLACE B OU    :
              PLACE C 1: 500           2 -952
"""
    assert lire_rapport(texte)["gains"]["PLACE C"] == 1500


def test_tierce_place_c_variantes_reelles():
    for brut, attendu in (("C10: 500", 10500), ("C21: 000", 21000), ("C 7: 500", 7500)):
        texte = f"TIERCE DU SAMEDI\n ARR : 1 - 2 - 3\n PLACE C\n   PLACE B OU    :\n   PLACE {brut}             -493\n"
        assert lire_rapport(texte)["gains"]["PLACE C"] == attendu
