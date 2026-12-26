"""Visuel PNG d'un pronostic final, à publier à la main. Dessiné par code, sans IA."""

from __future__ import annotations

import datetime as dt
import io
import sys
from math import comb

from PIL import Image, ImageDraw, ImageFont


def visible(record: dict, principale: bool) -> bool:
    """Course principale (même en tendance), ou final que le système conseille de jouer."""
    if record.get("apres_course"):
        return False
    if len((record.get("decision") or {}).get("selection") or []) < 5:
        return False
    if principale:
        return True
    return not record.get("provisoire") and (record.get("conseiller_tickets") or {}).get("status") == "jouer"


def creer(record: dict) -> bytes:
    r = record
    m = r["meta"]
    d = r["decision"]
    img = Image.new("RGB", (1080, 1350), "#0e2a1d"); g = ImageDraw.Draw(img)
    def police(t, gras=True):
        return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if gras else ''}.ttf", t)
    def texte(y, s, t, couleur="white", gras=True, x=540, ancre="ma", largeur=980):
        while g.textlength(s, font=police(t, gras)) > largeur: t -= 2
        g.text((x, y), s, font=police(t, gras), fill=couleur, anchor=ancre)
    heure = lambda s: f"{dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc):%H h %M}"
    jour = f"{dt.date.fromisoformat(r['date']):%d/%m/%Y}"
    code = r["race_id"].rsplit("-", 1)[-1].upper()
    texte(50, "MEGASUS", 80, "#f4c542")
    texte(155, "TENDANCE DU MATIN (provisoire)" if r.get("provisoire") else "PRONOSTIC FINAL", 36)
    texte(230, " ".join(m["name"].split()), 52)
    texte(305, f"{m['hippodrome']} · {code} · {jour}", 34, "#cfe3d8", False)
    texte(355, f"Départ {heure(m['start_time'])} · Analyse {heure(r.get('stored_at') or dt.datetime.now(dt.timezone.utc).isoformat())} (heure de Ouaga)", 30, "#cfe3d8", False)
    # 8 chevaux : la sélection, complétée par le classement du système
    noms = {c["numero"]: c["cheval"] for c in (r.get("classement") or []) + (d.get("selection") or [])}
    ordre = [c["numero"] for c in d["selection"]]
    ordre += [c["numero"] for c in r["classement"] if c["numero"] not in ordre]
    huit = ordre[:8]
    for i, num in enumerate(huit):
        y = 405 + i * 56
        g.rounded_rectangle((60, y, 1020, y + 50), 14, fill="white" if i < 5 else "#cfe3d8")
        texte(y + 25, str(num), 30, "#16794a", x=115, ancre="mm")
        texte(y + 25, noms[num], 28, "#10231a", x=175, ancre="lm", largeur=820)
    g.text((60, 870), "Formules (au choix)", font=police(32), fill="#f4c542")
    g.text((1020, 874), "mise · réussite passée", font=police(24, False), fill="#cfe3d8", anchor="ra")
    # réussite mesurée sur les courses de même type, quand le dépôt est disponible
    try:
        sys.path.insert(0, "."); import app
        taux = app.reussites([e for e in app.evaluations(version="tendance" if r.get("provisoire") else "final")
                              if e.get("classe") == d.get("classe")])
    except ImportError:
        taux = {}
    formules = [("Couplé, 1 base + 4", "Couplé, 1 base + 4", 4 * 500), ("Tiercé en 5 chevaux", "Tiercé, 5 chevaux combinés", comb(5, 3) * 200),
                ("Quarté en 5 chevaux", "Quarté, 5 chevaux combinés", comb(5, 4) * 200), ("4+1 en 5 chevaux", "4+1, 5 chevaux combinés", 300),
                ("4+1 en 8 chevaux", None, comb(8, 5) * 300)]
    for i, (nom, cle, mise) in enumerate(formules):
        y = 930 + i * 52
        g.text((60, y), nom, font=police(30, False), fill="white")
        gagne, total = taux.get(cle, (0, 0))
        part = f"{gagne / total:.0%} sur {total}" if total >= 20 else "—"
        g.text((1020, y), f"{mise:,} F · {part}".replace(",", " "), font=police(30), fill="white", anchor="ra")
    if (r.get("conseiller_tickets") or {}).get("status") != "jouer":
        texte(1190, "Course incertaine : le système conseille de s'abstenir", 28, "#f4c542")
    texte(1235, "Aucun gain n'est garanti. Jouer comporte un risque de perte.", 28, "#ffd9d9", False)
    texte(1282, "Réservé aux majeurs. Ne misez que ce que vous pouvez perdre.", 28, "#ffd9d9", False)
    sortie = io.BytesIO()
    img.save(sortie, "PNG")
    return sortie.getvalue()
