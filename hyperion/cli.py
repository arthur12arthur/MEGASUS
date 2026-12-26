"""Interface en ligne de commande d'Hyperion.

Commandes :

    hyperion run        analyse une course (JSON) et affiche / stocke le rapport
    hyperion demo       analyse une course synthétique de démonstration
    hyperion backtest   backtest sur N courses synthétiques (labo Ouroboros)
    hyperion calibrate  calibre la concentration du Monte Carlo (walk-forward)
    hyperion evaluate   évaluation du soir sur un historique stocké
    hyperion metrics    métriques historiques de rentabilité
    hyperion source-metrics  classement historique des sources externes
    hyperion watch      mode vivant : alerte Telegram si l'ordre des chevaux change avant le départ
    hyperion decide     moteur de décision qui lit un rapport (JSON ou texte collé)
    hyperion backtest-real  backtest sur courses réelles collectées
    hyperion collect-history  collecte d'un historique réel (API PMU) pour le backtesting

Toutes les commandes acceptent ``--json`` pour une sortie machine.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from hyperion.config import ROOT, Settings
from hyperion.pipeline import run_pipeline
from hyperion.synthetic import SyntheticProvider


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="sortie JSON exploitable")
    parser.add_argument("--date", help="date de la course (AAAA-MM-JJ)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hyperion",
        description="Hyperion — système d'analyse et de prédiction hippique",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="analyser une course depuis un JSON")
    run.add_argument("--input", help="chemin du journal structuré (JSON)")
    run.add_argument(
        "--auto", action="store_true",
        help="récupérer automatiquement le journal LONAB du jour (sans --input)",
    )
    run.add_argument("--panel", help="JSON des pronostics du panel externe")
    run.add_argument("--odds", help="JSON des cotes les plus récentes")
    run.add_argument(
        "--pmu", action="store_true",
        help="enrichir les partants (musique, driver, cote directe) via l'API PMU",
    )
    run.add_argument(
        "--pmu-json",
        help="enrichir depuis un fichier JSON « participants » PMU déjà téléchargé",
    )
    run.add_argument("--store", action="store_true", help="stocker le rapport dans data/runs")
    run.add_argument("--deliver", action="store_true", help="envoyer via Telegram/email")
    run.add_argument(
        "--force", action="store_true",
        help="autoriser une nouvelle analyse manuelle même si un rapport existe déjà",
    )
    _add_common(run)

    run_pmu = subparsers.add_parser(
        "run-pmu", help="secours : trouver la course QUINTE du jour dans le programme PMU officiel"
    )
    run_pmu.add_argument("--panel", help="JSON des pronostics du panel externe")
    run_pmu.add_argument("--odds", help="JSON des cotes les plus récentes")
    run_pmu.add_argument("--store", action="store_true", help="stocker le rapport dans data/runs")
    run_pmu.add_argument("--deliver", action="store_true", help="envoyer via Telegram/email")
    run_pmu.add_argument(
        "--force", action="store_true",
        help="autoriser une nouvelle analyse manuelle même si un rapport existe déjà",
    )
    _add_common(run_pmu)

    run_race = subparsers.add_parser(
        "run-race", help="analyser une course PMU précise (ex. R1C3), à la date choisie"
    )
    run_race.add_argument("--race", required=True, help="référence exacte de la course, ex. R1C3")
    run_race.add_argument("--panel", help="JSON des pronostics du panel externe")
    run_race.add_argument("--odds", help="JSON des cotes les plus récentes")
    run_race.add_argument("--store", action="store_true", help="stocker le rapport dans data/runs")
    run_race.add_argument("--deliver", action="store_true", help="envoyer via Telegram/email")
    run_race.add_argument(
        "--force", action="store_true",
        help="autoriser une nouvelle analyse manuelle même si un rapport existe déjà",
    )
    run_race.add_argument(
        "--automatic", action="store_true",
        help="marquer l’analyse comme générée par l’automatisation intermédiaire",
    )
    run_race.add_argument("--automatic-key", help="clé date:RnCm de déduplication automatique")
    _add_common(run_race)

    demo = subparsers.add_parser("demo", help="démonstration sur course synthétique")
    demo.add_argument("--seed", type=int, default=7)
    demo.add_argument("--index", type=int, default=1)
    _add_common(demo)

    coll = subparsers.add_parser(
        "collect-history", help="collecte d'un historique réel (API PMU) pour le backtesting"
    )
    coll.add_argument("--from", dest="date_from", required=True, help="AAAA-MM-JJ")
    coll.add_argument("--to", dest="date_to", required=True, help="AAAA-MM-JJ")
    coll.add_argument("--scope", choices=("quinte", "france", "all"), default="france")
    coll.add_argument("--out", default="data/history")
    coll.add_argument("--delay", type=float, default=0.3)
    coll.add_argument("--force", action="store_true")

    dec = subparsers.add_parser("decide", help="moteur de décision : lit un rapport (JSON stocké ou texte collé)")
    dec.add_argument("--run", help="chemin d'un rapport JSON, ou « latest » (par défaut)")
    dec.add_argument("--text", help="fichier texte d'un rapport collé, ou « - » pour l'entrée standard")
    dec.add_argument("--json", action="store_true", help="sortie JSON")

    watch = subparsers.add_parser("watch", help="mode vivant : surveille les cotes jusqu'au départ, alerte si l'ordre change")
    watch.add_argument("--run", help="rapport JSON à suivre (défaut : l'analyse du jour)")
    watch.add_argument("--interval", type=float, default=600.0, help="secondes entre deux relevés")
    watch.add_argument("--stop-before", type=float, default=12.0, help="minutes avant le départ pour le dernier point")
    watch.add_argument("--no-final", action="store_true", help="pas de message final de confirmation")

    rb = subparsers.add_parser(
        "backtest-real", help="backtest sur courses RÉELLES (historique collecté)"
    )
    rb.add_argument("--history", default="data/history")
    rb.add_argument("--out", default="data/backtest/report.json")
    rb.add_argument("--limit", type=int, default=None, help="échantillon aléatoire de N courses")

    backtest = subparsers.add_parser("backtest", help="backtest sur courses synthétiques")
    backtest.add_argument("--n", type=int, default=30, help="nombre de courses")
    backtest.add_argument("--seed", type=int, default=42)
    backtest.add_argument("--concentration", type=float, default=None)
    _add_common(backtest)

    calibrate = subparsers.add_parser("calibrate", help="calibrer la concentration (MC)")
    calibrate.add_argument("--n", type=int, default=20)
    calibrate.add_argument("--seed", type=int, default=42)
    _add_common(calibrate)

    evaluate = subparsers.add_parser("evaluate", help="évaluation du soir")
    evaluate.add_argument("--results", help="JSON des résultats officiels")
    evaluate.add_argument("--auto", action="store_true", help="récupère l'arrivée officielle PMU et enregistre le bilan")
    evaluate.add_argument("--deliver", action="store_true", help="envoie le bilan par Telegram/email (avec --auto)")
    _add_common(evaluate)

    metrics = subparsers.add_parser("metrics", help="métriques historiques de rentabilité")
    metrics.add_argument("--root", default="data/evaluations", help="répertoire des évaluations JSON")
    metrics.add_argument("--json", action="store_true", help="sortie JSON")

    source_metrics = subparsers.add_parser(
        "source-metrics", help="classer les sources externes sur les arrivées officielles"
    )
    source_metrics.add_argument("--runs", default="data/runs", help="répertoire des rapports de runs")
    source_metrics.add_argument("--evaluations", default="data/evaluations", help="répertoire des évaluations")
    source_metrics.add_argument("--json", action="store_true", help="sortie JSON")

    return parser


# --------------------------------------------------------------------------
# Commandes
# --------------------------------------------------------------------------


def is_post_race(pmu_status: dict[str, Any] | None) -> bool:
    """Vrai si l'enrichissement PMU révèle que la course est déjà courue."""
    if not pmu_status:
        return False
    return any("déjà courue" in w for w in pmu_status.get("warnings", []))


def after_departure(meta: Any, now: dt.datetime | None = None) -> bool:
    """Vrai si la course est déjà partie d'après l'heure de départ du programme."""
    start = getattr(meta, "start_time", None)
    if start is None or start.tzinfo is None:
        return False
    return (now or dt.datetime.now(dt.timezone.utc)) >= start


def minutes_to_departure(meta: Any, now: dt.datetime | None = None) -> float | None:
    """Minutes avant le départ (négatif si parti), ou None si l'heure est inconnue."""
    start = getattr(meta, "start_time", None)
    if start is None or start.tzinfo is None:
        return None
    return (start - (now or dt.datetime.now(dt.timezone.utc))).total_seconds() / 60.0


def final_lead_min() -> float:
    """Fenêtre du pronostic FINAL : moins de N minutes avant le départ (défaut 100)."""
    import os

    try:
        return float(os.environ.get("HYPERION_FINAL_LEAD_MIN", "100"))
    except ValueError:
        return 100.0


def is_tendance(meta: Any, now: dt.datetime | None = None) -> bool:
    """Vrai pour une analyse faite longtemps avant le départ (cotes encore peu fiables)."""
    left = minutes_to_departure(meta, now)
    return left is not None and left > final_lead_min()


def cmd_watch(args: argparse.Namespace) -> int:
    import time
    from pathlib import Path

    import requests

    from hyperion.delivery import Delivery
    from hyperion.evaluation.results import is_analysis
    from hyperion.live import run_watch
    from hyperion.reader import latest_run

    settings = Settings()
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    try:
        path = Path(args.run) if args.run else latest_run()
        record = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Surveillance impossible : {exc}", file=sys.stderr)
        return 0
    if not is_analysis(record) or (not args.run and str(record.get("date")) != today):
        print("Aucune analyse du jour à surveiller.", file=sys.stderr)
        return 0
    delivery = Delivery(settings)

    def send(text: str) -> None:
        print(text)
        if settings.dry_run:
            return
        for report in delivery.send_telegram([text]):
            if not report.ok:
                print(f"[telegram] échec : {report.detail}", file=sys.stderr)

    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
    status = run_watch(
        record, session, now_fn=lambda: dt.datetime.now(dt.timezone.utc), sleep_fn=time.sleep, send=send,
        interval_s=args.interval, stop_before_min=args.stop_before, final=not args.no_final,
        log=lambda m: print(m, file=sys.stderr),
    )
    print(f"Surveillance : {status}", file=sys.stderr)
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    from pathlib import Path

    from hyperion.decision import decide, render
    from hyperion.reader import ReportUnreadable, latest_run, read_record, read_text

    try:
        if args.text:
            text = sys.stdin.read() if args.text == "-" else Path(args.text).read_text(encoding="utf-8")
            rows, source, meta = read_text(text)
        else:
            path = latest_run() if args.run in (None, "latest") else Path(args.run)
            rows, source, meta = read_record(path)
        decision = decide(rows, system_ranking=[x for x in meta.get("ranking", []) if x], cote_source=source)
    except (ReportUnreadable, ValueError, OSError) as exc:
        print(f"Décision impossible : {exc}", file=sys.stderr)
        return 1
    print(json.dumps(decision.as_dict(), ensure_ascii=False, indent=2) if args.json else render(decision))
    return 0


def cmd_backtest_real(args: argparse.Namespace) -> int:
    from pathlib import Path

    from hyperion.evaluation.realbacktest import run_backtest

    report = run_backtest(Path(args.history), limit=args.limit)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    g = report["global"]
    print(f"{g.get('courses', 0)} courses évaluées ({report['courses_ignorees']} ignorées)")
    print(f"gagnant en tête : système {g.get('system_top1')} | marché {g.get('market_top1')} | hasard {g.get('random_top1')}")
    print(f"gagnant dans le top 5 : système {g.get('system_top5')} | marché {g.get('market_top5')} | hasard {g.get('random_top5')}")
    print(f"rapport : {out}")
    return 0


def cmd_collect_history(args: argparse.Namespace) -> int:
    import datetime as _dt
    from pathlib import Path

    import requests

    from hyperion.history import collect_day

    start = _dt.date.fromisoformat(args.date_from)
    end = _dt.date.fromisoformat(args.date_to)
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
    day, total = start, 0
    while day <= end:
        try:
            n = collect_day(day, Path(args.out), session, args.scope, args.delay, args.force)
            total += n
            print(f"{day} : {n} course(s)", file=sys.stderr)
        except Exception as exc:  # un jour en échec ne bloque pas les suivants
            print(f"{day} : ÉCHEC ({exc})", file=sys.stderr)
        day += _dt.timedelta(days=1)
    print(f"Total : {total} course(s)", file=sys.stderr)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from hyperion.external import HttpPanelProvider, ManualPanelProvider
    from hyperion.ingestion import JsonFileProvider
    from hyperion.storage import JsonStore

    settings = Settings()
    if getattr(args, "input", None):
        race = JsonFileProvider(args.input).fetch(_parse_date(args.date))
    elif getattr(args, "auto", False):
        from hyperion.lonab_auto import LonabAutoProvider

        race = LonabAutoProvider(settings).fetch(_parse_date(args.date))
    elif getattr(args, "command", None) == "run-pmu":
        from hyperion.pmu_auto import PmuAutoProvider

        race = PmuAutoProvider(
            timeout_s=settings.lonab_timeout_s,
            max_retries=settings.lonab_max_retries,
        ).fetch(_parse_date(args.date))
    elif getattr(args, "command", None) == "run-race":
        from hyperion.pmu_race import PmuRaceProvider
        from hyperion.ingestion import IngestionError

        try:
            race = PmuRaceProvider(
                timeout_s=settings.lonab_timeout_s,
                max_retries=settings.lonab_max_retries,
            ).fetch(_parse_date(args.date), args.race)
        except IngestionError as exc:
            print(f"Analyse manuelle impossible : {exc}", file=sys.stderr)
            return 2
    else:
        print("Erreur : fournissez --input <journal.json>, --auto, run-pmu ou run-race.", file=sys.stderr)
        return 2

    pmu_status: dict[str, Any] | None = None
    if getattr(args, "pmu", False) or getattr(args, "pmu_json", None):
        from hyperion.pmu import enrich_from_pmu, load_payload

        payload = load_payload(args.pmu_json) if getattr(args, "pmu_json", None) else None
        race, pmu_status = enrich_from_pmu(
            race, payload, timeout_s=settings.lonab_timeout_s,
            max_retries=settings.lonab_max_retries,
        )
        print(f"Enrichissement PMU : {pmu_status['status']}", file=sys.stderr)

    latest_odds: dict[str, float] = {}
    if args.odds:
        latest_odds = {
            str(k): float(v)
            for k, v in json.loads(Path(args.odds).read_text(encoding="utf-8")).items()
        }

    picks: list[Any] = []
    if args.panel:
        payload = json.loads(Path(args.panel).read_text(encoding="utf-8"))
        picks = ManualPanelProvider(payload).fetch(race)
    else:
        # Le chemin automatique ne doit pas transformer l'absence de fichier
        # panel en absence silencieuse de sources : il consulte les URL
        # configurées, et le provider trace chaque source indisponible.
        panel_sources = tuple(dict.fromkeys(
            (*settings.reference_panel, *settings.external_url_templates)
        ))
        picks = HttpPanelProvider(
            settings.external_url_templates,
            timeout_s=settings.lonab_timeout_s,
            max_retries=settings.lonab_max_retries,
            settings=settings,
        ).fetch(race, panel=panel_sources)

    result = run_pipeline(race, settings, latest_odds=latest_odds, external_picks=picks)
    if pmu_status is not None:
        result.record["pmu"] = pmu_status
    if getattr(args, "automatic", False):
        result.record["execution_mode"] = "automatic_intermediate"
        result.record["automatic_key"] = args.automatic_key or f"{race.meta.date}:{race.race_id}"

    if args.json:
        print(json.dumps(result.record, ensure_ascii=False, indent=2, default=str))
    else:
        for block in result.blocks.values():
            print(block)
            print()

    late = is_post_race(pmu_status) or after_departure(race.meta)
    late_warning = (
        "⚠ ANALYSE APRÈS LE DÉPART : la course était déjà partie quand l'analyse a tourné "
        "(déclenchement en retard). Pronostic affiché à titre indicatif ; il n'est PAS compté "
        "dans les statistiques."
    )
    if late:
        result.record["apres_course"] = True
        result.record["avertissement"] = late_warning
        result.blocks = {"avertissement": late_warning, **result.blocks}
        print(
            "Course déjà partie : analyse a posteriori ENREGISTRÉE avec avertissement "
            "(exclue des statistiques).",
            file=sys.stderr,
        )

    tendance = (not late) and is_tendance(race.meta)
    if tendance:
        tendance_warning = (
            "⏳ TENDANCE DU MATIN (provisoire) : les cotes bougent encore beaucoup. "
            "Le pronostic FINAL sera publié environ 1 h 30 avant le départ et remplacera celui-ci."
        )
        result.record["provisoire"] = True
        result.record["avertissement"] = tendance_warning
        result.blocks = {"avertissement": tendance_warning, **result.blocks}

    if args.store:
        store = JsonStore(settings=settings)
        existing = store.load(str(result.record.get("race_id") or ""), store.record_date(result.record))
        if existing and not existing.get("apres_course") and not getattr(args, "force", False):
            if existing.get("provisoire") and not tendance and not late:
                # Le pronostic FINAL (proche du départ) remplace la tendance du matin.
                result.record["remplace_tendance"] = True
                final_note = "✅ PRONOSTIC FINAL : il remplace la tendance du matin."
                result.blocks = {"avertissement": final_note, **result.blocks}
            else:
                # Un pronostic d'avant-course déjà stocké n'est jamais écrasé (ni par une
                # autre tendance, ni par une analyse tardive, ni par un second final).
                # Seuls les enregistrements « après course » et les tendances remplacées
                # par un final peuvent être remplacés.
                print(
                    "Pronostic d'avant-course déjà stocké : il n'est pas écrasé, "
                    "la présente analyse n'est pas enregistrée.",
                    file=sys.stderr,
                )
                return 0
        from hyperion.evaluation.results import conserver_tendance

        conserver_tendance(existing, result.record)
        path = store.save(result.record)
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        print(f"Rapport stocké : {shown}", file=sys.stderr)

    if args.deliver and not late:
        from hyperion.delivery import Delivery

        try:
            from hyperion.visuel import creer, visible

            if visible(result.record, principale=not getattr(args, "race", None)):
                envoi = Delivery(settings).send_photo(creer(result.record), "Visuel à publier")
                print(f"[visuel] {envoi.ok} : {envoi.detail}")
        except Exception as exc:  # un visuel raté ne doit pas bloquer le pronostic
            print(f"::warning title=Visuel non créé::{type(exc).__name__}: {exc}")

    if args.deliver:
        from hyperion.delivery import Delivery

        if not tendance and not late:
            # chaque envoi porte son nom et son heure (UTC = Ouagadougou)
            heure = dt.datetime.now(dt.timezone.utc).strftime("%H:%M")
            note = result.blocks.pop("avertissement", "✅ PRONOSTIC FINAL")
            result.blocks = {"avertissement": f"{note} · {heure}", **result.blocks}

        reports = Delivery(settings).deliver(
            subject=f"Hyperion — {race.race_id}",
            messages=list(result.blocks.values()),
        )
        for report in reports:
            print(f"[{report.channel}] {report.ok} — {report.detail}", file=sys.stderr)
        failures = [report for report in reports if not report.ok]
        if not settings.dry_run and failures:
            detail = " ; ".join(f"{report.channel}: {report.detail}" for report in failures)
            print(
                "::warning::Livraison du rapport détaillé échouée ou partielle — "
                f"{detail}. Le rapport reste stocké et le workflow continue.",
                file=sys.stderr,
            )
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from hyperion.synthetic import SyntheticProvider

    settings = Settings()
    provider = SyntheticProvider(seed=args.seed)
    synthetic = provider.race(dt.date.today(), index=args.index)
    # La demo simule une derive de cote realiste entre la publication du PDF
    # et l'instant de l'analyse : c'est tout l'interet de MarketWatch.
    drifted = _drift_odds(synthetic.market_odds, args.seed + args.index)
    result = run_pipeline(synthetic.race, settings, latest_odds=drifted)
    if args.json:
        payload = result.record
        payload["_verite_latente"] = synthetic.true_ranking()
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        for block in result.blocks.values():
            print(block)
            print()
        print("VÉRITÉ (capacité latente, non vue par le système) :")
        for position, horse_id in enumerate(synthetic.true_ranking()[:5], start=1):
            horse = synthetic.race.by_id(horse_id)
            if horse and horse.number is not None:
                print(f"  {position}. n°{horse.number} · {horse.name}")
            else:
                print(f"  {position}. {horse.name if horse else horse_id}")
    return 0


def cmd_backtest(args: argparse.Namespace) -> int:
    from hyperion.lab import Ouroboros, aggregate
    from hyperion.synthetic import SyntheticProvider

    provider = SyntheticProvider(seed=args.seed)
    ouroboros = Ouroboros()
    runs = []
    for index in range(args.n):
        synthetic = provider.race(dt.date(2026, 1, 1) + dt.timedelta(days=index), index=index + 1)
        actual = synthetic.simulate_outcome(seed=1000 + index)
        runs.append(ouroboros.evaluate_shadow(synthetic.race, actual))
    summary = aggregate(runs)
    if args.json:
        print(json.dumps({"summary": summary, "runs": [r.as_dict() for r in runs]},
                         ensure_ascii=False, indent=2, default=str))
    else:
        print(f"Backtest sur {args.n} courses synthétiques\n")
        print(f"  Gagnant dans le Top 5 : {summary.get('winner_in_top5', 0) * 100:.1f}%")
        print(f"  Gagnant en tête      : {summary.get('winner_in_top1', 0) * 100:.1f}%")
        print(f"  Recouvrement Top 5   : {summary.get('mean_top5_overlap', 0) * 100:.1f}%")
        if summary.get("mean_log_loss") is not None:
            print(f"  Log loss moyenne     : {summary['mean_log_loss']:.4f}")
        if summary.get("mean_brier") is not None:
            print(f"  Brier moyen          : {summary['mean_brier']:.4f}")
        # Référence : le marché (cote la plus basse) aurait-il fait mieux ?
        market_wins = sum(
            1 for index, run in enumerate(runs)
            if _market_top5(provider, args.seed, index) and run.actual_order
            and run.actual_order[0] in _market_top5(provider, args.seed, index)
        )
        if runs:
            print(f"\n  Référence marché (favori des cotes) : "
                  f"{market_wins / len(runs) * 100:.1f}%")
    return 0


def _drift_odds(odds: dict[str, float], salt: int) -> dict[str, float]:
    """Simule une evolution de cote entre la publication du PDF et l'analyse."""
    import random

    rng = random.Random(salt)
    out: dict[str, float] = {}
    for horse_id, value in odds.items():
        factor = 1.0 + rng.choice((-0.22, -0.10, 0.0, 0.12, 0.28))
        out[horse_id] = round(max(1.2, value * factor), 2)
    return out


def _market_top5(provider: SyntheticProvider, seed: int, index: int) -> list[str]:
    synthetic = provider.race(dt.date(2026, 1, 1) + dt.timedelta(days=index), index=index + 1)
    return [h.horse_id for h in synthetic.race.order_by_odds()[:5]]


def cmd_calibrate(args: argparse.Namespace) -> int:
    from hyperion.lab import Ouroboros
    from hyperion.synthetic import SyntheticProvider

    provider = SyntheticProvider(seed=args.seed)
    races = [
        provider.race(dt.date(2026, 1, 1) + dt.timedelta(days=i), index=i + 1)
        for i in range(args.n)
    ]
    results = {
        synthetic.race.race_id: synthetic.simulate_outcome(seed=2000 + i)
        for i, synthetic in enumerate(races)
    }
    ouroboros = Ouroboros()
    best, scores = ouroboros.calibrate_concentration(
        [s.race for s in races], results
    )
    if args.json:
        print(json.dumps({"best": best, "scores": scores}, indent=2))
    else:
        print("Calibration de la concentration (protocole glissant)\n")
        for concentration, score in sorted(scores.items()):
            marker = "  <-- retenu" if concentration == best else ""
            print(f"  concentration {concentration:<5} : log loss {score:.4f}{marker}")
        print(f"\nConcentration retenue : {best}")
    return 0


def cmd_evaluate_auto(args: argparse.Namespace) -> int:
    """Évaluation du soir : arrivée officielle PMU -> bilan enregistré -> message court."""
    import requests

    from hyperion.evaluation import results as ev
    from hyperion.storage import JsonStore

    settings = Settings()
    # Le rattrapage inclut les analyses tardives : elles reçoivent leur résultat
    # mais restent marquées et exclues des statistiques avant-course.
    records = [r for r in JsonStore().all_records() if ev.is_analysis(r, include_after_course=True)]
    pending = [r for r in records if not ev.eval_path(r).exists()]
    # Abandon : les analyses jamais évaluables (hippodrome inconnu au parsing LONAB, nom de
    # texte au lieu du nom du prix) restent « en attente » pour toujours et retéléchargeaient
    # leur programme PMU à chaque passage. Au-delà de HYPERION_EVAL_MAX_AGE_DAYS jours
    # (défaut 14), on cesse de les réessayer ; le log garde la trace des abandonnés.
    limite = ev.max_age_days()
    abandoned = [r for r in pending if ev.too_old(r, limit=limite)]
    pending = [r for r in pending if not ev.too_old(r, limit=limite)]
    if abandoned:
        print(
            f"{len(abandoned)} enregistrement(s) abandonné(s) (jamais évaluables, plus de {limite} jours) : "
            + ", ".join(str(r.get("race_id")) for r in abandoned[:12])
            + ("…" if len(abandoned) > 12 else "")
            + " — hippodrome inconnu ou course introuvable côté PMU ; seuil : HYPERION_EVAL_MAX_AGE_DAYS.",
            file=sys.stderr,
        )
    if not pending:
        print("Aucune course à évaluer.", file=sys.stderr)
        return 0
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36"
    payment_kw = {"include_payments": True}
    try:
        official = ev.fetch_official_results(
            pending, session, log=lambda m: print(m, file=sys.stderr), **payment_kw
        )
    except TypeError as exc:
        # Compatibilité avec les doubles de test et extensions externes qui
        # exposent encore la signature historique sans ``include_payments``.
        if "include_payments" not in str(exc):
            raise
        official = ev.fetch_official_results(
            pending, session, log=lambda m: print(m, file=sys.stderr)
        )
    done = []
    for rec in pending:
        got = official.get(str(rec.get("race_id")))
        if got is None:
            continue
        bilan = ev.evaluate_record(rec, got)
        ev.save_evaluation(bilan, rec)
        done.append(bilan)
    print(f"{len(done)} course(s) évaluée(s) sur {len(pending)} en attente.", file=sys.stderr)
    cum = ev.cumulative(ev.load_evaluations())
    messages = [ev.render_evening(b, cum) for b in done]
    for text in messages:
        print(text)
    if args.deliver and messages:
        from hyperion.delivery import Delivery

        reports = Delivery(settings).deliver(subject="Hyperion — résultat du jour", messages=messages)
        for report in reports:
            print(f"[{report.channel}] {report.ok} — {report.detail}", file=sys.stderr)
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    from hyperion.evaluation import EveningEvaluation
    from hyperion.models import OfficialResult
    from hyperion.storage import JsonStore

    if getattr(args, "auto", False):
        return cmd_evaluate_auto(args)
    store = JsonStore()
    records = store.all_records()
    results: dict[str, OfficialResult] = {}
    if args.results:
        payload = json.loads(Path(args.results).read_text(encoding="utf-8"))
        for item in payload:
            official = OfficialResult.from_dict(item)
            results[official.race_id] = official

    evaluation = EveningEvaluation().cumulative(records, results)
    if args.json:
        print(json.dumps(evaluation.as_dict(), ensure_ascii=False, indent=2, default=str))
    else:
        from hyperion.evaluation import summarise

        print(summarise(evaluation))
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    from hyperion.evaluation.metrics import summarize
    from hyperion.evaluation.results import load_evaluations

    report = summarize(load_evaluations(Path(args.root)))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        g = report["global"]
        roi = "indisponible" if g["roi_pct"] is None else f"{g['roi_pct']:.2f} %"
        print(f"{g['courses']} course(s), {g['tickets']} ticket(s)")
        print(f"Mise engagée : {g['mise_fcfa']} FCFA")
        print(f"Gains connus : {g['gains_fcfa']} FCFA · net : {g['net_fcfa']} FCFA · ROI : {roi}")
        print(f"Paiements indisponibles : {g['paiements_indisponibles']}")
    return 0


def cmd_source_metrics(args: argparse.Namespace) -> int:
    from hyperion.evaluation.source_metrics import load_json_dir, summarize_source_quality

    report = summarize_source_quality(load_json_dir(Path(args.runs)), load_json_dir(Path(args.evaluations)))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Courses évaluées : {report['courses_evaluees']}")
        for row in report["classement"]:
            print(
                f"{row['source']} — Top 5 {row['taux_top5_pct']}% sur {row['courses']} course(s) "
                f"— disponibilité {row['disponibilite_pct']}% — {row['niveau']}"
            )
        print("Références :")
        for name, row in report["references"].items():
            print(f"{name} — Top 5 {row['taux_top5_pct']}% sur {row['courses']} course(s)")
    return 0


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------


def _parse_date(raw: str | None) -> dt.date | None:
    if not raw:
        return None
    try:
        return dt.date.fromisoformat(raw)
    except ValueError:
        raise SystemExit(f"date invalide : {raw} (format attendu AAAA-MM-JJ)")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "run": cmd_run,
        "run-pmu": cmd_run,
        "run-race": cmd_run,
        "demo": cmd_demo,
        "backtest": cmd_backtest,
        "calibrate": cmd_calibrate,
        "evaluate": cmd_evaluate,
        "metrics": cmd_metrics,
        "source-metrics": cmd_source_metrics,
        "collect-history": cmd_collect_history,
        "backtest-real": cmd_backtest_real,
        "decide": cmd_decide,
        "watch": cmd_watch,
    }
    return handlers[args.command](args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
