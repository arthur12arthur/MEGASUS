"""Tendance du matin : analyse provisoire de toutes les courses du jour.

Le pronostic à 90 minutes (workflow des courses intermédiaires) la remplace ensuite.
"""
import datetime as dt
import glob
import json
import subprocess
import sys
from pathlib import Path

MARGE_MIN = 105  # plus près du départ, on laisse faire le pronostic final


def sans_cotes(fichier) -> bool:
    """Tendance enregistrée avant l'arrivée des cotes : à refaire."""
    r = json.loads(Path(fichier).read_text(encoding="utf-8"))
    return bool(r.get("provisoire")) and not (r.get("decision") or {}).get("selection")


def a_analyser(courses, date: dt.date, maintenant: dt.datetime, racine: Path = Path(".")):
    dossier = racine / f"data/runs/{date:%Y/%m/%d}"
    for c in courses:
        depart = dt.datetime.fromisoformat(c["start_time"])
        deja = glob.glob(str(dossier / f"*-r{c['meeting']}c{c['course']}.json"))
        if not c.get("is_reference") and all(sans_cotes(f) for f in deja) and depart - maintenant > dt.timedelta(minutes=MARGE_MIN):
            yield c


def enregistrer(date):
    git = ["git", "-c", "user.name=hyperion-bot", "-c", "user.email=hyperion-bot@users.noreply.github.com"]
    subprocess.run(git + ["add", "data/runs"], check=True)
    if subprocess.run(git + ["diff", "--cached", "--quiet"]).returncode:
        subprocess.run(git + ["commit", "-qm", f"chore(runs): tendance du matin {date}"], check=True)
        subprocess.run(git + ["pull", "--rebase", "-q", "origin", "main"], check=True)
        subprocess.run(git + ["push", "-q"], check=True)


def resume(date, racine: Path = Path(".")):
    lignes = []
    for f in glob.glob(str(racine / f"data/runs/{date:%Y/%m/%d}/*.json")):
        r = json.loads(Path(f).read_text(encoding="utf-8"))
        # sans cotes, pas de sélection : on donne alors le classement du système
        choix = (r.get("decision") or {}).get("selection") or r.get("classement") or []
        sel = [str(s.get("numero")) for s in choix]
        if r.get("provisoire") and sel:
            code = Path(f).stem.rsplit("-", 1)[-1].upper()
            note = "" if (r.get("decision") or {}).get("selection") else " (sans cotes, indicatif)"
            lignes.append(f"{code} {(r.get('meta') or {}).get('hippodrome', '')} : {'-'.join(sel[:5])}{note}")
    return sorted(lignes)


def envoyer(date, lignes) -> bool:
    """Envoie sur Telegram et Gmail. False si l'un des deux canaux échoue."""
    from hyperion.config import Settings
    from hyperion.delivery import Delivery

    titre = f"⏳ Tendance du matin {date} (provisoire, {dt.datetime.now(dt.timezone.utc):%H:%M}) : {len(lignes)} course(s)"
    messages = [titre + "\n" + "\n".join(lignes[i:i + 60]) for i in range(0, len(lignes), 60)]
    tout_ok = True
    for r in Delivery(Settings()).deliver(subject=titre, messages=messages or [titre]):
        print(f"[{r.channel}] {r.ok} : {r.detail}", flush=True)
        if not r.ok:
            tout_ok = False
            print(f"::error title=Envoi {r.channel} échoué::{r.detail}", flush=True)
    return tout_ok


def main():
    date = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else dt.datetime.now(dt.timezone.utc).date()
    tableau = Path(f"data/schedules/{date}.json")
    if not tableau.exists():
        subprocess.run([sys.executable, "scripts/intermediate_scheduler.py", "build", "--date", str(date),
                        "--out", str(tableau)], check=True)
    courses = json.loads(tableau.read_text(encoding="utf-8"))["courses"]
    faites = echecs = 0
    envoyees: set[str] = set()
    livraison_ok = True

    def publier():
        nonlocal livraison_ok
        nouvelles = [l for l in resume(date) if l not in envoyees]
        if nouvelles:
            livraison_ok &= envoyer(date, nouvelles)
            envoyees.update(nouvelles)

    envoyees.update(resume(date))
    for c in courses:
        # recalculé à chaque tour : l'heure avance pendant les analyses
        if not list(a_analyser([c], date, dt.datetime.now(dt.timezone.utc))):
            continue
        try:
            ok = subprocess.run([sys.executable, "-m", "hyperion.cli", "run-race", "--race", c["race"],
                                 "--date", str(date), "--store", "--force"], timeout=300).returncode == 0
        except subprocess.TimeoutExpired:
            ok = False
        faites += ok
        echecs += not ok
        if ok and faites % 10 == 0:  # par lots, pour limiter les redéploiements Vercel
            publier()  # un envoi par lot : sans attendre la fin (plus d'une heure)
            enregistrer(date)
    publier()
    enregistrer(date)
    print(f"{faites} analyse(s), {echecs} échec(s)")
    return 1 if (echecs and not faites) or not livraison_ok else 0


if __name__ == "__main__":
    raise SystemExit(main())
