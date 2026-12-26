"""Interface web de MEGASUS (lecture seule) : pronostics, tickets et bilan."""
import glob
import json
from html import escape
from pathlib import Path

from hyperion.evaluation.bilan import JEUX, formules, lignes

RACINE = Path(__file__).resolve().parent
ACTIONS = "https://github.com/arthur12arthur/MEGASUS/actions"
STYLE = """:root{color-scheme:light dark}body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:46rem;padding:1rem}
nav a{display:inline-block;padding:.6rem .9rem;margin:0 .3rem .5rem 0;border:1px solid #16794a;border-radius:.5rem;color:inherit;text-decoration:none}
nav a.actif{background:#16794a;color:#fff}section{border:1px solid #8886;border-radius:.6rem;padding:.2rem 1rem;margin:1rem 0}
.n{display:inline-block;min-width:2.2rem;text-align:center;border-radius:2rem;background:#16794a;color:#fff;margin-right:.3rem}
div.t{overflow-x:auto}table{border-collapse:collapse;width:100%}td,th{padding:.35rem .5rem;border-bottom:1px solid #8884;text-align:right;white-space:nowrap}
td:first-child,th:first-child{text-align:left}"""


def lire(fichier):
    try:
        return json.loads(Path(fichier).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def tableau(titres, rangees):
    tete = "".join(f"<th>{escape(t)}</th>" for t in titres)
    corps = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in r) + "</tr>" for r in rangees)
    return f"<div class=t><table><tr>{tete}</tr>{corps}</table></div>"


def pronostics():
    fichiers = glob.glob(str(RACINE / "data/runs/*/*/*/*.json"))
    if not fichiers:
        return "<p>Aucune analyse disponible.</p>"
    jour = max(Path(f).name[:8] for f in fichiers)
    html = f"<h2>Analyses du {jour[6:]}/{jour[4:6]}/{jour[:4]}</h2>"
    for f in sorted(x for x in fichiers if Path(x).name.startswith(jour)):
        rec = lire(f) or {}
        dec, meta = rec.get("decision") or {}, rec.get("meta") or {}
        sel = [s.get("numero") for s in dec.get("selection") or [] if s.get("numero") is not None]
        if len(sel) < 5:
            continue
        tickets = ""
        for jeu in [j for j in (meta.get("bet_type"), "Couplé") if j in JEUX]:
            for nom, bases in formules(jeu):
                ls = lignes(sel, JEUX[jeu][0], bases)
                texte = " / ".join("-".join(map(str, c)) for c in ls)
                tickets += f"<p><b>{jeu}, {nom}</b> : {len(ls) * JEUX[jeu][1]} FCFA<br>{texte}</p>"
        boules = "".join(f"<span class=n>{n}</span>" for n in sel[:5])
        html += (f"<section><h3>{escape(str(meta.get('name')))} · {escape(str(meta.get('hippodrome')))}</h3>"
                 f"<p>Course {escape(str(dec.get('classe') or '?'))}</p><p>{boules}</p>"
                 f"<details><summary>Voir les tickets possibles</summary>{tickets}</details></section>")
    return html


def bilan():
    courses = lire(RACINE / "data/metrics/bilan_financier.json") or []
    total, detail = {}, []
    for c in reversed(courses):
        for p in c.get("paris", []):
            t = total.setdefault((p["jeu"], p["formule"]), [0, 0, 0])
            t[0] += 1
            t[1] += p["mise"]
            t[2] += p["gain"]
            detail.append((c["date"], c["course"], p["jeu"], p["formule"], p["mise"], p["gain"], p["net"]))
    if not detail:
        return "<p>Aucun rapport officiel pour le moment.</p>"
    resume = [(f"{j}, {f}", n, m, g, g - m) for (j, f), (n, m, g) in sorted(total.items())]
    return ("<h2>Bilan (FCFA, si le ticket avait été joué)</h2>"
            + tableau(("Ticket", "Courses", "Misé", "Gagné", "Net"), resume)
            + "<h2>Dernières courses</h2>"
            + tableau(("Date", "Course", "Jeu", "Formule", "Mise", "Gain", "Net"), detail[:80]))


def page(chemin):
    est_bilan = chemin == "/bilan"
    a, b = ("", " class=actif") if est_bilan else (" class=actif", "")
    return (f"<!doctype html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>MEGASUS</title><style>{STYLE}</style><h1>MEGASUS</h1><nav><a href='/'{a}>Pronostics</a>"
            f"<a href='/bilan'{b}>Bilan</a><a href='{ACTIONS}'>Lancer une analyse</a></nav>"
            f"{bilan() if est_bilan else pronostics()}<p><small>Les paris comportent un risque de perte.</small></p></html>")


def app(environ, start_response):
    chemin = environ.get("PATH_INFO") or "/"
    if chemin == "/health":
        corps, genre = json.dumps({"service": "megasus", "status": "ok", "engine": "hyperion"}), "application/json"
    else:
        corps, genre = page(chemin), "text/html"
    donnees = corps.encode("utf-8")
    start_response("200 OK", [("Content-Type", f"{genre}; charset=utf-8"), ("Content-Length", str(len(donnees)))])
    return [donnees]
