"""Interface web de MEGASUS : pronostics, historique, statistiques, bilan et diagnostic."""
import datetime as dt
import glob
import hmac
import json
import os
import re
import urllib.request
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from hyperion.evaluation.bilan import JEUX, comparaison, formules, jouer, lignes, sans_doublons

RACINE = Path(__file__).resolve().parent
DEPOT = "arthur12arthur/MEGASUS"
WORKFLOWS = {"tendance-matin.yml": "Tendance du matin", "intermediate-run.yml": "Courses intermédiaires dues",
             "daily.yml": "Course nationale", "evaluation.yml": "Évaluation des résultats", "bilan.yml": "Bilan financier"}
STYLE = """:root{color-scheme:light dark}body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:46rem;padding:1rem}
nav a,button,select,input{font:inherit;display:inline-block;padding:.5rem .8rem;margin:0 .3rem .5rem 0;border:1px solid #16794a;border-radius:.5rem}
nav a{color:inherit;text-decoration:none}nav a.actif,button{background:#16794a;color:#fff}
section{border:1px solid #8886;border-radius:.6rem;padding:.2rem 1rem;margin:1rem 0}
.n{display:inline-block;min-width:2.2rem;text-align:center;border-radius:2rem;background:#16794a;color:#fff;margin-right:.3rem}
div.t{overflow-x:auto}table{border-collapse:collapse;width:100%}td,th{padding:.35rem .5rem;border-bottom:1px solid #8884;text-align:right;white-space:nowrap}
td:first-child,th:first-child{text-align:left}"""
PAGES = {"/": "Pronostics", "/stats": "Statistiques", "/bilan": "Bilan", "/diagnostic": "Diagnostic", "/lancer": "Lancer"}


def lire(fichier):
    try:
        return json.loads(Path(fichier).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def tableau(titres, rangees):
    tete = "".join(f"<th>{escape(t)}</th>" for t in titres)
    corps = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in r) + "</tr>" for r in rangees)
    return f"<div class=t><table><tr>{tete}</tr>{corps}</table></div>"


def jours():
    trouves = {Path(f).name[:8] for f in glob.glob(str(RACINE / "data/runs/*/*/*/*.json"))}
    return sorted((f"{j[:4]}-{j[4:6]}-{j[6:]}" for j in trouves if j.isdigit()), reverse=True)


def code_course(race_id, date):
    """R1C3 ; pour la course nationale, la réunion est lue dans le tableau du jour."""
    m = re.search(r"-r(\d+)c(\d+)$", race_id)
    if m:
        return f"R{m[1]}C{m[2]}"
    m = re.search(r"-c(\d+)$", race_id)
    if not m:
        return ""
    for c in (lire(RACINE / f"data/schedules/{date}.json") or {}).get("courses", []):
        if c.get("is_reference") and c.get("course") == int(m[1]):
            return f"R{c['meeting']}C{m[1]}"
    return f"C{m[1]}"


def evaluations(depuis="", version="final"):
    return [e for e in sans_doublons(RACINE, version) if e["date"] >= depuis and len(e.get("arrivee_top5") or []) >= 3]


def reussites(evs):
    """{ticket: (réussites, courses)} mesuré sur les arrivées réelles."""
    s = {}

    def noter(nom, ok):
        g, n = s.get(nom, (0, 0))
        s[nom] = (g + bool(ok), n + 1)

    for e in evs:
        sel, arr = e["selection"], e["arrivee_top5"]
        noter("Simple gagnant (1er choix)", sel[0] == arr[0])
        noter("Simple placé (1er choix)", sel[0] in arr[:3])
        noter("Couplé placé (2 premiers choix)", set(sel[:2]) <= set(arr[:3]))
        for jeu in JEUX:
            for nom, bases in formules(jeu):
                r = jouer(sel, arr, jeu, bases)
                if r:
                    noter(f"{jeu}, {nom}", r["gagnant"])
    return s


def pronostics(q):
    dates = jours()
    if not dates:
        return "<p>Aucune analyse disponible.</p>"
    date = q.get("date") if q.get("date") in dates else dates[0]
    filtre = re.sub(r"[^RC0-9]", "", q.get("course", "").upper())
    options = "".join(f"<option{' selected' if d == date else ''}>{d}</option>" for d in dates)
    html = (f"<form><select name=date>{options}</select><input name=course size=10 value='{filtre}' "
            "placeholder='R1 ou R1C3'><button>Rechercher</button></form>")
    stats, courses = {}, []
    for version in ("final", "tendance"):
        for e in evaluations(version=version):
            stats.setdefault((version, e.get("classe")), []).append(e)
    for f in glob.glob(str(RACINE / f"data/runs/{date.replace('-', '/')}/*.json")):
        rec = lire(f) or {}
        code = code_course(Path(f).stem, date)
        if filtre and not (code == filtre or code.startswith(filtre + "C")):
            continue
        courses.append(([int(x) for x in re.findall(r"\d+", code)] or [99], code, rec))
    cache = {}
    for _, code, rec in sorted(courses, key=lambda c: c[0]):
        dec, meta = rec.get("decision") or {}, rec.get("meta") or {}
        sel = [s.get("numero") for s in dec.get("selection") or [] if s.get("numero") is not None]
        if len(sel) < 5:
            # pas de sélection (cotes absentes) : la course reste visible
            ordre = [str(r.get("numero")) for r in rec.get("classement") or []][:5]
            html += (f"<section><h3>{code} · {escape(str(meta.get('hippodrome')))}</h3>"
                     f"<p>{escape(str(meta.get('name')))}<br><b>"
                     + (f"Course {escape(str(dec.get('classe')))} : {len(sel)} chevaux retenus : {'-'.join(map(str, sel))}</b></p>"
                        if sel else "Cotes insuffisantes : pas encore classée</b></p>"
                        f"<p><small>Ordre indicatif, sans les cotes : {'-'.join(ordre) or '—'}</small></p>")
                     + "</section>")
            continue
        classe = dec.get("classe")
        cle = ("tendance" if rec.get("provisoire") else "final", classe)
        if cle not in cache:
            cache[cle] = reussites(stats.get(cle, []))
        taux = cache[cle]
        rangs = []
        simples = (("Simple gagnant (1er choix)", sel[:1]), ("Simple placé (1er choix)", sel[:1]),
                   ("Couplé placé (2 premiers choix)", sel[:2]))
        choix = [(nom, "-".join(map(str, c)), "—") for nom, c in simples]
        for jeu, (taille, mise) in JEUX.items():
            for nom, bases in formules(jeu):
                ls = lignes(sel, taille, bases)
                choix.append((f"{jeu}, {nom}", " / ".join("-".join(map(str, c)) for c in ls), f"{len(ls) * mise} F"))
        for nom, texte, cout in choix:
            g, n = taux.get(nom, (0, 0))
            rangs.append((nom, texte, cout, f"{g / n:.0%} sur {n}" if n else "—"))
        etat = "⏳ Tendance du matin (provisoire)" if rec.get("provisoire") else "Pronostic final"
        if rec.get("apres_course"):
            etat = "Analyse faite après le départ"
        boules = "".join(f"<span class=n>{n}</span>" for n in sel[:5])
        matin = ((rec.get("tendance") or {}).get("decision") or {}).get("selection") or []
        if matin:
            boules += f"<br><small>Tendance du matin : {'-'.join(str(s.get('numero')) for s in matin[:5])}</small>"
        html += (f"<section><h3>{code} · {escape(str(meta.get('hippodrome')))}</h3>"
                 f"<p>{escape(str(meta.get('name')))}<br>Course {escape(str(classe or '?'))} · <b>{etat}</b></p><p>{boules}</p>"
                 f"<details><summary>Tickets possibles et réussite passée</summary>"
                 f"{tableau(('Ticket', 'Numéros', 'Mise', 'Réussite'), rangs)}</details></section>")
    return html


def statistiques(q):
    depuis = q.get("depuis", "") if re.fullmatch(r"\d{4}-\d\d-\d\d", q.get("depuis", "")) else ""
    version = "tendance" if q.get("version") == "tendance" else "final"
    evs = evaluations(depuis, version)
    choix = "".join(f"<option value={v}{' selected' if v == version else ''}>{t}</option>"
                    for v, t in (("final", "Pronostic final"), ("tendance", "Tendance du matin")))
    html = (f"<form><select name=version>{choix}</select> Depuis le <input type=date name=depuis value='{depuis}'><button>Calculer</button></form>"
            f"<p>{len(evs)} course(s) avec résultat. Vide = tout l’historique.</p>")
    for classe in ["toutes"] + sorted({str(e.get("classe")) for e in evs}):
        groupe = [e for e in evs if classe in ("toutes", str(e.get("classe")))]
        rangs = [(k, f"{g / n:.0%}", f"{g} / {n}") for k, (g, n) in reussites(groupe).items()]
        if rangs:
            html += f"<h2>Courses : {escape(classe)}</h2>" + tableau(("Ticket", "Réussite", "Gagnées"), rangs)
    return html + "<p>Réussir souvent ne veut pas dire gagner de l’argent : voir le Bilan.</p>"


def bilan_version(fichier):
    total, detail = {}, []
    for c in reversed(lire(RACINE / "data/metrics" / fichier) or []):
        for p in c.get("paris", []):
            t = total.setdefault((p["jeu"], p["formule"]), [0, 0, 0])
            t[0] += 1
            t[1] += p["mise"]
            t[2] += p["gain"]
            detail.append((c["date"], c["course"], p["jeu"], p["formule"], p["mise"], p["gain"], p["net"]))
    resume = [(f"{j}, {f}", n, m, g, g - m) for (j, f), (n, m, g) in sorted(total.items())]
    return (tableau(("Ticket", "Courses", "Misé", "Gagné", "Net"), resume) + "<h3>Dernières courses</h3>"
            + tableau(("Date", "Course", "Jeu", "Formule", "Mise", "Gain", "Net"), detail[:80]))


def bilan(q):
    rangs = [(d, n, t, "pas publié" if f is None else f) for d, n, t, f in comparaison(RACINE)[:80]]
    return ("<p>FCFA, si le ticket avait été joué. Les deux versions ne sont jamais additionnées.</p>"
            "<h2>Pronostic final</h2>" + bilan_version("bilan_financier.json")
            + "<h2>Tendance du matin</h2>" + bilan_version("bilan_tendance.json")
            + "<h2>Tendance contre final (bons sur 5)</h2>" + tableau(("Date", "Course", "Tendance", "Final"), rangs))


def diagnostic(q):
    rangs = []
    for date in jours()[:10]:
        prevues = (lire(RACINE / f"data/schedules/{date}.json") or {}).get("courses", [])
        runs = [lire(f) or {} for f in glob.glob(str(RACINE / f"data/runs/{date.replace('-', '/')}/*.json"))]
        tendances = sum(bool(r.get("provisoire") or r.get("tendance")) for r in runs)
        rangs.append((date, len(prevues) or "—", len(runs), tendances, sum(bool(r.get("apres_course")) for r in runs)))
    evs = evaluations()
    return ("<h2>Diagnostic</h2>" + tableau(("Date", "Prévues", "Analysées", "Tendances", "Après départ"), rangs)
            + f"<p>Dernier résultat évalué : {max((e['date'] for e in evs), default='aucun')}</p>")


def configure():
    return bool(os.environ.get("MEGASUS_GITHUB_TOKEN")) and len(os.environ.get("MEGASUS_CODE", "")) >= 8


def lancer(q):
    actions = f"<p><a href='https://github.com/{DEPOT}/actions'>Voir l’avancement sur GitHub</a></p>"
    if not configure():
        return ("<p>Les boutons de lancement ne sont pas encore activés : ajouter dans Vercel les variables "
                "MEGASUS_GITHUB_TOKEN et MEGASUS_CODE (8 caractères au moins), puis redéployer.</p>" + actions)
    boutons = "".join(f"<button name=workflow value='{k}'>{v}</button>" for k, v in WORKFLOWS.items())
    return (f"<form method=post action=/lancer><p>Code secret <input type=password name=code required></p>{boutons}</form>"
            + actions)


def declencher(champs):
    attendu = os.environ.get("MEGASUS_CODE", "")
    if not configure() or not hmac.compare_digest(champs.get("code", "").encode(), attendu.encode()):
        return "<p>Code refusé.</p>"
    nom = champs.get("workflow")
    if nom not in WORKFLOWS:
        return "<p>Action inconnue.</p>"
    requete = urllib.request.Request(
        f"https://api.github.com/repos/{DEPOT}/actions/workflows/{nom}/dispatches", data=b'{"ref":"main"}',
        headers={"Authorization": f"Bearer {os.environ['MEGASUS_GITHUB_TOKEN']}", "User-Agent": "megasus"})
    try:
        urllib.request.urlopen(requete, timeout=15)
    except OSError as exc:
        return f"<p>Échec du lancement : {escape(str(exc))}</p>"
    return f"<p>Lancement demandé : {WORKFLOWS[nom]}. Les résultats arrivent après la fin du workflow.</p>"


def page(chemin, q=None, message=""):
    chemin = chemin if chemin in PAGES else "/"
    vue = {"/": pronostics, "/stats": statistiques, "/bilan": bilan, "/diagnostic": diagnostic, "/lancer": lancer}[chemin]
    liens = "".join(f"<a href='{k}'{' class=actif' if k == chemin else ''}>{v}</a>" for k, v in PAGES.items())
    return (f"<!doctype html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>MEGASUS</title><style>{STYLE}</style><h1>MEGASUS</h1><nav>{liens}</nav>{message}{vue(q or {})}"
            "<p><small>Les paris comportent un risque de perte.</small></p></html>")


def app(environ, start_response):
    chemin = environ.get("PATH_INFO") or "/"
    q = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
    message = ""
    if environ.get("REQUEST_METHOD") == "POST" and chemin == "/lancer":
        taille = min(int(environ.get("CONTENT_LENGTH") or 0), 2000)
        champs = parse_qs(environ["wsgi.input"].read(taille).decode("utf-8", "replace"))
        message = declencher({k: v[0] for k, v in champs.items()})
    if chemin == "/health":
        corps, genre = json.dumps({"service": "megasus", "status": "ok", "engine": "hyperion"}), "application/json"
    else:
        corps, genre = page(chemin, q, message), "text/html"
    donnees = corps.encode("utf-8")
    start_response("200 OK", [("Content-Type", f"{genre}; charset=utf-8"), ("Content-Length", str(len(donnees)))])
    return [donnees]
