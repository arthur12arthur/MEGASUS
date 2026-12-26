"""Bilan financier : rapports PMU'B réellement publiés par la LONAB, appliqués à la sélection.

Usage : python -m hyperion.evaluation.bilan        (télécharge les rapports manquants)
        python -m hyperion.evaluation.bilan --hors-ligne
Aucun gain n'est estimé : sans rapport officiel, le gain reste « inconnu ».
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import re
import subprocess
import sys
from itertools import combinations
from pathlib import Path

BASE = "https://lonab.bf/sites/default/files/{d:%Y-%m}/"
NOMS = ("Res41_{d:%d_%m_%Y}.pdf", "Res41_{d:%d-%m-%Y}.pdf",
        "Res_{d:%d_%m_%Y}_TIERCE.pdf", "Res_{d:%d_%m_%Y}_QUARTE.pdf")
JEUX = {"Couplé": (2, 500), "Tiercé": (3, 200), "Quarté": (4, 200), "4+1": (5, 300)}
FORMULES = {"5 chevaux combinés": 0, "1 base + 4": 1, "2 bases + 3": 2}


def montant(brut: str) -> int | None:
    """Sépare le montant du nombre de gagnants (« 1 771 500   49 » -> 1771500)."""
    colonnes = re.split(r"\s{2,}", brut.strip())
    if len(colonnes) > 1:
        return int(re.sub(r"\D", "", colonnes[0]))
    groupes = colonnes[0].split()
    # Texte sans colonnes : les montants LONAB sont des multiples de 50 FCFA.
    fin = 1
    while fin < len(groupes) and len(groupes[fin]) == 3:
        fin += 1
    while fin > 1 and int(groupes[fin - 1]) % 50:
        fin -= 1
    if fin == len(groupes) and fin > 1:  # le dernier groupe est le nombre de gagnants
        fin -= 1
    return int("".join(groupes[:fin]))


def lire_rapport(texte: str) -> dict | None:
    titre = re.search(r"(4\s*\+\s*1|QUART[EÉ]|TIERC[EÉ])\W{0,4}DU\s", texte, re.I)
    arrivee = re.search(r"ARR\s*:\s*([\d \-]+)", texte, re.I)
    if not titre or not arrivee:
        return None
    t = titre.group(1).upper()
    jeu = "4+1" if "+" in t else "Quarté" if t.startswith("QUART") else "Tiercé"
    gains = {}
    # Tiercé : un tampon superposé fait lire « PLACE C 1: 500 » pour 1 500.
    texte = re.sub(r"PLACE C[ \t]*(\d[\d ]*):[ \t]*(\d{3})", r"PLACE C : \1 \2  0 ", texte)
    for label in ("ORDRE", "DESORDRE", "BONUS", "GAGNANT", "PLACE A", "PLACE B", "PLACE C"):
        m = re.search(rf"(?<![A-Z]){label}\s*:[ \t]*(\d[\d \t]*)", texte)
        if m:
            gains[label] = montant(m.group(1))
    return {"jeu": jeu, "arrivee": [int(n) for n in re.findall(r"\d+", arrivee.group(1))], "gains": gains}


def telecharger(date: dt.date, session, cache: Path) -> list[dict]:
    fichier = cache / f"{date}.json"
    if fichier.exists():
        return json.loads(fichier.read_text(encoding="utf-8"))
    trouves = []
    for nom in NOMS:
        url = BASE.format(d=date) + nom.format(d=date)
        try:
            r = session.get(url, timeout=30)
            if not r.ok:
                continue
            texte = subprocess.run(["pdftotext", "-layout", "-", "-"], input=r.content,
                                   capture_output=True, check=True).stdout.decode("utf-8", "replace")
        except FileNotFoundError:
            raise SystemExit("pdftotext manquant : installer poppler-utils")
        except Exception as exc:
            print(f"  ! {url} : {exc}", file=sys.stderr)
            continue
        rapport = lire_rapport(texte)
        if rapport:
            trouves.append({**rapport, "source": url})
    if trouves:  # rien trouvé = on réessaiera au prochain passage
        cache.mkdir(parents=True, exist_ok=True)
        fichier.write_text(json.dumps(trouves, ensure_ascii=False, indent=1), encoding="utf-8")
    return trouves


def lignes(selection: list[int], taille: int, bases: int) -> list[tuple[int, ...]]:
    fixes, reste = selection[:bases], selection[bases:5]
    return [tuple(fixes) + c for c in combinations(reste, taille - bases)]


def categorie(jeu: str, ligne: tuple[int, ...], arrivee: list[int]) -> str | None:
    """L'ordre joué est inconnu : on compte le désordre (hypothèse prudente)."""
    s = set(ligne)
    if jeu == "Couplé":
        for nom, paire in (("GAGNANT", (0, 1)), ("PLACE B", (0, 2)), ("PLACE C", (1, 2))):
            if s == {arrivee[i] for i in paire}:
                return nom
        return None
    if s == set(arrivee[:len(ligne)]):
        return "DESORDRE"
    if jeu == "4+1" and set(arrivee[:4]) <= s:
        return "BONUS"
    return None


def jouer(selection, arrivee, jeu, bases, rapport=None) -> dict | None:
    taille, mise_unitaire = JEUX[jeu]
    if len(selection) < 5 or len(arrivee) < max(taille, 3) or bases > taille:
        return None
    toutes = lignes(selection, taille, bases)
    gagnantes = [c for c in (categorie(jeu, l, arrivee) for l in toutes) if c]
    mise = len(toutes) * mise_unitaire
    gain = None
    if rapport and all(c in rapport["gains"] for c in gagnantes):
        gain = sum(rapport["gains"][c] for c in gagnantes)
    return {"mise": mise, "gagnant": bool(gagnantes), "categories": gagnantes, "gain": gain}


def formules(jeu: str):
    taille = JEUX[jeu][0]
    return [(nom, b) for nom, b in FORMULES.items() if b <= taille and not (taille == 5 and b)]


def evaluations_par_version(racine: Path, version: str = "final") -> list[dict]:
    """Évaluations d'une seule version : « final » ou « tendance ». Jamais mélangées."""
    fiches = {}
    for f in glob.glob(str(racine / "data/runs/*/*/*/*.json")):
        rec = json.loads(Path(f).read_text(encoding="utf-8"))
        fiches[rec.get("race_id")] = rec
    out = []
    for f in glob.glob(str(racine / "data/evaluations/**/*.json"), recursive=True):
        ev = json.loads(Path(f).read_text(encoding="utf-8"))
        # les anciennes évaluations n'ont pas de « type » : on le lit dans la fiche
        type_ = ev.get("type") or ("tendance" if fiches.get(ev.get("race_id"), {}).get("provisoire") else "final")
        if version == "tendance" and ev.get("tendance"):
            ev = {**ev, **ev["tendance"]}
        elif type_ != version or ev.get("exclu_des_statistiques"):
            continue
        out.append(ev)
    return out


def sans_doublons(racine: Path, version: str = "final") -> list[dict]:
    """Une même course analysée deux fois ne compte qu'une fois (dernière analyse gardée)."""
    heures = {}
    for f in glob.glob(str(racine / "data/runs/*/*/*/*.json")):
        rec = json.loads(Path(f).read_text(encoding="utf-8"))
        heures[rec.get("race_id")] = str(rec.get("stored_at") or "")
    uniques = {}
    for ev in evaluations_par_version(racine, version):
        if len(ev.get("selection") or []) < 5:
            continue
        cle = (ev["date"], tuple(ev.get("arrivee_top5") or []))
        ancien = uniques.get(cle)
        if not ancien or heures.get(ev.get("race_id"), "") >= heures.get(ancien.get("race_id"), ""):
            uniques[cle] = ev
    return sorted(uniques.values(), key=lambda e: (e["date"], str(e.get("race_id"))))


def comparaison(racine: Path) -> list[tuple]:
    """Une ligne par course ayant une tendance : (date, course, bons tendance, bons final)."""
    finals = {e["race_id"]: e for e in sans_doublons(racine, "final")}
    lignes_ = []
    for t in sans_doublons(racine, "tendance"):
        f = finals.get(t["race_id"])
        lignes_.append((t["date"], " ".join(str(t.get("course") or t["race_id"]).split()),
                        t["bons_dans_top5"], f["bons_dans_top5"] if f else None))
    return sorted(lignes_, reverse=True)


def calculer(racine: Path, version: str, session=None) -> tuple[list, dict]:
    courses, stats = [], {}
    for ev in sans_doublons(racine, version):
        sel, arr = ev.get("selection") or [], ev.get("arrivee_top5") or []
        if len(arr) < 3:
            continue
        date = dt.date.fromisoformat(ev["date"])
        cache = racine / "data/payments"
        if session:
            rapports = telecharger(date, session, cache)
        else:
            c = cache / f"{date}.json"
            rapports = json.loads(c.read_text(encoding="utf-8")) if c.exists() else []
        # Un rapport n'est attribué à la course que si les 3 premiers concordent.
        officiel = next((r for r in rapports if r["arrivee"][:3] == arr[:3]), None)
        ligne = {"date": ev["date"], "course": " ".join(str(ev.get("course") or ev["race_id"]).split()),
                 "classe": ev.get("classe") or "?", "selection": sel[:5], "arrivee": arr, "paris": []}
        for jeu in JEUX:
            for nom, bases in formules(jeu):
                simu = jouer(sel, arr, jeu, bases)
                if not simu:
                    continue
                for groupe in (ligne["classe"], "toutes"):
                    s = stats.setdefault((groupe, jeu, nom), {"n": 0, "succes": 0, "lg": 0, "mise": 0,
                                                             "n_off": 0, "mise_off": 0, "gain_off": 0})
                    s["n"] += 1
                    s["succes"] += simu["gagnant"]
                    s["lg"] += len(simu["categories"])
                    s["mise"] += simu["mise"]
                # Bilan réel : uniquement le jeu du jour (ou le couplé) avec rapport publié.
                if officiel and jeu in (officiel["jeu"], "Couplé"):
                    reel = jouer(sel, arr, jeu, bases, officiel)
                    if reel and reel["gain"] is not None:
                        ligne["paris"].append({"jeu": jeu, "formule": nom, "mise": reel["mise"],
                                               "gain": reel["gain"], "net": reel["gain"] - reel["mise"]})
                        for groupe in (ligne["classe"], "toutes"):
                            s = stats[(groupe, jeu, nom)]
                            s["n_off"] += 1
                            s["mise_off"] += reel["mise"]
                            s["gain_off"] += reel["gain"]
        courses.append(ligne)
    return courses, stats


def tableaux(titre: str, courses: list, stats: dict) -> list[str]:
    md = ["", f"## {titre} : quelle formule ?", "",
          "« Rapport moyen nécessaire » = ce que chaque ligne gagnante devrait payer en moyenne pour rentrer dans ses frais.", "",
          "| Courses | Jeu | Formule | Nb | Réussite | Rapport moyen nécessaire | Courses chiffrées | Mise | Gain | Net |",
          "|---|---|---|--:|--:|--:|--:|--:|--:|--:|"]
    for (groupe, jeu, nom), s in sorted(stats.items()):
        seuil = f"{round(s['mise'] / s['lg']):,}".replace(",", " ") if s["lg"] else "jamais gagné"
        chiffre = (s["mise_off"], s["gain_off"], s["gain_off"] - s["mise_off"]) if s["n_off"] else ("—",) * 3
        md.append(f"| {groupe} | {jeu} | {nom} | {s['n']} | {s['succes'] / s['n']:.0%} | {seuil} | {s['n_off']} | "
                  + " | ".join(map(str, chiffre)) + " |")
    md += ["", f"## {titre} : course par course (rapports officiels trouvés)", "",
           "| Date | Course | Classe | Sélection | Arrivée | Jeu | Formule | Mise | Gain | Net |",
           "|---|---|---|---|---|---|---|--:|--:|--:|"]
    for c in reversed(courses):
        for p in c["paris"]:
            md.append(f"| {c['date']} | {c['course']} | {c['classe']} | {'-'.join(map(str, c['selection']))} | "
                      f"{'-'.join(map(str, c['arrivee']))} | {p['jeu']} | {p['formule']} | {p['mise']} | {p['gain']} | {p['net']} |")
    return md


def construire(racine: Path, session=None) -> str:
    courses, stats = calculer(racine, "final", session)
    matin, stats_matin = calculer(racine, "tendance", session)
    md = ["# Bilan financier de la sélection (montants en FCFA)", "",
          "Simulation : « si ce ticket avait été joué ». Courses analysées après le départ exclues.",
          "Ordre non compté (désordre seulement). Rapports ECD non inclus.",
          "Pronostic final et tendance du matin sont comptés séparément, jamais additionnés."]
    md += tableaux("Pronostic final", courses, stats)
    md += tableaux("Tendance du matin", matin, stats_matin)
    lignes_ = comparaison(racine)
    md += ["", "## Tendance contre final (bons chevaux sur 5)", "",
           "| Date | Course | Tendance | Final |", "|---|---|--:|--:|"]
    md += [f"| {d} | {n} | {t} | {'pas publié' if f is None else f} |" for d, n, t, f in lignes_]
    deux = [(t, f) for _, _, t, f in lignes_ if f is not None]
    if deux:
        md += ["", f"Sur les {len(deux)} course(s) ayant les deux : tendance {sum(t for t, _ in deux) / len(deux):.2f}/5, "
                   f"final {sum(f for _, f in deux) / len(deux):.2f}/5."]
    md += tickets_du_jour(racine)
    sortie = racine / "data/metrics"
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "bilan_financier.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    # bilan_financier.json garde son format et ne contient que les finaux (lu par d'autres applications)
    (sortie / "bilan_financier.json").write_text(json.dumps(courses, ensure_ascii=False, indent=1), encoding="utf-8")
    (sortie / "bilan_tendance.json").write_text(json.dumps(matin, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(1 for c in courses if c["paris"])
    return f"{len(courses)} finaux ({n} avec rapport officiel), {len(matin)} tendances -> data/metrics/bilan_financier.md"


def tickets_du_jour(racine: Path) -> list[str]:
    """Lignes à jouer pour les analyses de la date la plus récente."""
    fichiers = glob.glob(str(racine / "data/runs/*/*/*/*.json"))
    if not fichiers:
        return []
    jour = max(Path(f).name[:8] for f in fichiers)
    md = ["", f"## Tickets possibles — analyses du {jour[6:]}/{jour[4:6]}/{jour[:4]}"]
    for f in sorted(x for x in fichiers if Path(x).name.startswith(jour)):
        rec = json.loads(Path(f).read_text(encoding="utf-8"))
        dec, meta = rec.get("decision") or {}, rec.get("meta") or {}
        sel = [s.get("numero") for s in dec.get("selection") or [] if s.get("numero") is not None]
        jeu = meta.get("bet_type")
        if len(sel) < 5:
            continue
        md += ["", f"### {meta.get('name')} — {meta.get('hippodrome')} (course {dec.get('classe')})",
               f"Sélection : {'-'.join(map(str, sel[:5]))}"]
        for j in [x for x in (jeu, "Couplé") if x in JEUX]:
            for nom, b in formules(j):
                ls = lignes(sel, JEUX[j][0], b)
                md.append(f"- {j}, {nom} : {len(ls)} ligne(s), {len(ls) * JEUX[j][1]} FCFA → "
                          + " / ".join("-".join(map(str, l)) for l in ls))
    return md


def main() -> int:
    session = None
    if "--hors-ligne" not in sys.argv:
        import requests
        session = requests.Session()
        session.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
    print(construire(Path("."), session))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
