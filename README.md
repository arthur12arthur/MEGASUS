# 🏇 MEGASUS — analyse explicable de la course française relayée par la LONAB

MEGASUS est un système **explicable** d'analyse de la course hippique
**française** relayée par la LONAB / PMU'B pour le marché **burkinabè**. Il
implémente l'architecture unique *Hyperion*. **100 % gratuit**, entièrement
automatisable sur GitHub Actions, sans aucun service payant.

> **La LONAB est une source relais.** Les courses analysées se déroulent en
> France (Vincennes, ParisLongchamp, Chantilly, Auteuil, Cagnes-sur-Mer…) ;
> la LONAB publie le programme et prend les paris au Burkina Faso.

> L'architecture complète, module par module, est décrite dans
> **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** — c'est la source unique
> de vérité. Ce README est le mode d'emploi.

---

## Ce que fait le système

À partir du journal officiel du jour, Hyperion produit un rapport complet en
5 messages courts :

| Message | Contenu |
|---|---|
| **1/5 · Course** | identification de la course (double fuseau, clôture LONAB, pari du jour), discipline, avertissement d'identification incomplète |
| **2/5 · Décision** | classe attendue, sélection motivée par critères respectés, probabilités « gagnant » et « au moins 3 dans la sélection » |
| **3/5 · Classement du système (secondaire)** | classement interne (MonteCarlo + Borda + MetaFusion) et ses probabilités — avis complémentaire, pas une référence |
| **4/5 · Écarts système / marché** | HADES (valeur masquée) + comparaison au panel externe de 12 sources |
| **5/5 · Limites et détails** | couverture du score, données manquantes, dérive des cotes, filtrage, signature |

Chaque chiffre du rapport est accompagné de sa justification (poids, motif
d'élimination, écart de score, données manquantes) : rien n'est une boîte noire.

---

## Périmètre : course française, marché burkinabè

| Élément | Valeur | Où c'est géré |
|---|---|---|
| Lieu de la course | **France** (hippodromes PMU) | `RaceMeta.race_country` |
| Marché de paris | **Burkina Faso** (LONAB, PMU'B) | `RaceMeta.country` — vérifié avant analyse |
| Heure du départ | heure de **Paris** (UTC+1 l'hiver, UTC+2 l'été) | `hyperion/relay.py` |
| Heures du programme LONAB | heure de **Ouagadougou** (UTC+0) | lecture du PDF |
| Heure limite pour jouer | **clôture LONAB** ≈ départ − 10 min | `HYPERION_LONAB_CLOSING_MINUTES` |
| Jeu de la course | Type déclaré dans le programme ou la fiche de course ; sinon `indéterminé`, sans jeu inventé | `relay.lonab_game_for()` / `relay.game_from_course()` |

Le premier message du rapport affiche explicitement :
`Paris-Vincennes (France) · R1C4 · Trot attelé`, puis
`départ 14h15 à Ouagadougou (16h15 heure de Paris, écart 2 h) · clôture LONAB 14h05`,
le pari PMU'B du jour et les minutes restantes avant la clôture. Si la clôture
LONAB est passée — même si la course n'est pas encore partie en France — le
rapport s'ouvre sur **« ANALYSE HORS DÉLAI »**.

Sources des règles et des horaires : page PMU'B de la LONAB
(<https://lonab.bf/fr/pmub>) ; exemples de programmes relayés (départ 14h15 /
clôture 14h05 à Vincennes). Le délai de 10 minutes est une valeur observée,
paramétrable, et remplacée par l'heure de clôture imprimée quand le programme
la donne.

---

## Démarrage en 30 secondes

```bash
git clone https://github.com/arthur12arthur/MEGASUS.git
cd MEGASUS
pip install -e ".[dev]"

# Démonstration immédiate sur une course synthétique
python -m hyperion.cli demo

# Analyse d'une course réelle (journal structuré en JSON)
python -m hyperion.cli run --input data/samples/journal_2026-09-20.json \
    --panel data/samples/panel_2026-09-20.json \
    --odds  data/samples/cotes_fraiches_2026-09-20.json \
    --store
```

---

## Le pipeline

```
1. DataIngestion → 2. DisciplineDetector → 3. MarketWatch (AVANT filtrage)
→ 4. DataFilter (portillon) → 5. BaseScorer (compétitivité)
→ 6. ConsensusInterne (MonteCarlo + Borda + MetaFusion → classement)
→ 7. HADES → 8. ExternalConsensus (12 sources) → 9. ConfidenceIndex
→ 10. TicketDecision → 11. Storage → 12. Delivery → 13. EveningEvaluation + OfficialPayments (J+1)
```

**Point clé :** le PDF officiel est publié 2 à 3 jours avant la course, donc ses
cotes peuvent être obsolètes. MarketWatch est positionné **avant** le filtrage
pour que le filtrage dispose d'une cote à jour.

### Séparation stricte des scores

| Module | Produit | Ne produit jamais |
|---|---|---|
| `BaseScorer` | score de **compétitivité** (0–10) | un classement |
| `ConsensusInterne` | **classement** + probabilités | une note de compétitivité |
| `DataFilter` | groupe binaire retenu/écarté | un score de cheval |
| `HADES` | signal annexe | un filtre bloquant |
| `ExternalConsensus` | comparaison | une influence sur les scores internes |

---

## Résultats mesurés

Backtest de non-régression sur 40 courses synthétiques à vérité connue
(`python -m hyperion.cli backtest --n 40 --seed 2026`) :

| Mesure | Hyperion | Marché (cote) | Hasard |
|---|---|---|---|
| Gagnant dans le Top 5 | **80 %** | 80 % | ≈ 40 % (5/12) |
| Gagnant annoncé en tête | **35 %** | — | ≈ 8 % (1/12) |
| Score de Brier | **0.071** | — | — |
| Log-loss moyenne | **2.68** | — | **≈ 2.48** (ln 12) |

À lire honnêtement : sur le Top 5 le système **égale** le marché, et la
log-loss de **2.68 reste au niveau du hasard, voire au-dessus** — répartir
uniformément ses probabilités sur 8 à 16 partants donne ln(n) ≈ 2,08 à 2,77
(ln 12 ≈ 2,48), ce que les 2,68 du système n'améliorent pas. Le Brier bas
(0,071) reflète la facilité des courses synthétiques, pas une calibration
supérieure à une distribution uniforme. La référence marché ne mesure que le
Top 5 ; le comparatif « gagnant en tête » sur courses réelles est donné ci-dessous.

> ⚠️ Ces chiffres portent sur des courses **synthétiques** : ils valident la
> mécanique du pipeline (les observables portent bien un signal, les
> probabilités sont cohérentes). Battre un marché réel est une question
> empirique distincte, qui nécessite un historique de vraies courses — c'est
> exactement le rôle du module EveningEvaluation.

Sur **courses réelles**, le backtest de 2 057 courses
(`python -m hyperion.cli backtest-real`, rapport : `data/backtest/report.json`)
est sans ambiguïté : le classement interne fait **moins bien que le marché** —
gagnant en tête **20 %** contre **31 %** pour la cote (hasard : 9 %), Top 5 à
**64 %** contre **81 %**. C'est précisément pourquoi le rapport présente ce
classement comme un avis **secondaire** (message 3/5).

---

## Tester

```bash
python -m pytest              # suite complète, zéro accès réseau dans les tests unitaires
python -m hyperion.cli backtest --n 40   # non-régression
python -m hyperion.cli calibrate --n 20  # calibration walk-forward
python -m hyperion.cli metrics --json     # rentabilité historique versionnée
python -m hyperion.cli source-metrics --json  # qualité des sources vs marché/Hyperion
```

`metrics` ventile les mises par jeu et par statut de décision. Le ROI n'est
calculé que pour les tickets dont le dividende officiel LONAB est présent ;
les arrivées connues sans paiement restent explicitement « indisponibles ».

`source-metrics` compare chaque source externe à l'arrivée officielle, au
marché et au classement Hyperion. Une source indisponible est exclue du taux
de réussite et apparaît séparément comme indisponible. Le score prudent est
lissé sur les petits historiques et ne devient pas automatiquement un poids de
ticket. Le rapport quotidien est écrit dans `data/metrics/source_quality.json`.

La CI GitHub Actions exécute les tests + le backtest de non-régression sur
Python 3.11, 3.12 et 3.13 à chaque push.

---

## Automatisation quotidienne

Aucun serveur à maintenir — tout passe par GitHub Actions. Calendrier réel
(minutes décalées à dessein : GitHub retarde fortement les cron placés à
l'heure pile) :

| Workflow | Déclenchement (UTC) | Rôle |
|---|---|---|
| `daily.yml` | 04h53, rattrapages 07h41, 09h11, 10h23, 11h37, 12h11, puis 17h41 et 18h11 (courses du soir) | Analyse de la course du jour avant son départ ; l'étape « Déjà analysé aujourd'hui ? » évite tout doublon quand GitHub saute ou retarde un cron (cas du 24/11→01/12 : cron du matin partis après le départ → analyses `apres_course` hors bilans). Les créneaux 10h23-12h11 vérifient seulement que le Quinté n'est pas parti (sans attente) : passer avant le départ compte plus — et depuis le 02/12, une analyse **après le départ est refusée** (code 2), sauf `HYPERION_ANALYSE_APRES_DEPART=1`. L'évaluation du soir (21h53) tourne dans un **job séparé** : une annulation du job d'analyse ne l'emporte plus. |
| `evaluation.yml` | 23h47, 07h17, 12h07, 16h37, 19h53 et 21h31 | Évaluations du soir contre l'arrivée officielle PMU. Chaque passage ne télécharge que 4 programmes PMU au maximum (`HYPERION_MAX_EVAL_FETCHES`), traite les courses de la plus récente à la plus ancienne, et **abandonne** les analyses jamais évaluables au-delà de 14 jours (`HYPERION_EVAL_MAX_AGE_DAYS`) : les vieilles courses introuvables côté PMU (hippodrome inconnu au parsing) ne bloquent plus la file ni les messages « Aucune course à évaluer ». |
| `live.yml` | Toutes les 30 min (:03 et :33, de 08h03 à 20h33) | Veille marché pré-course : relit les cotes et n'alerte qu'en cas de vrai changement d'ordre |
| `collect-history.yml` | 04h11 | Collecte de l'historique réel (API publique PMU) pour le backtest |
| `intermediate-plan.yml` | 00h05 | Recense les courses du jour dans `data/schedules/AAAA-MM-JJ.json` |
| `intermediate-run.yml` | Toutes les 10 min | Lance au plus une course intermédiaire arrivée à départ − 90 min |

Les courses intermédiaires sont dédupliquées uniquement lorsqu'un rapport porte
`execution_mode: automatic_intermediate` et sa clé `automatic_key`. Une
analyse lancée depuis `manual-race.yml` reste donc indépendante : elle peut
être relancée manuellement avec `--force`, même si l'automatisation a déjà
traité la même course. Le planificateur exclut la course nationale de
référence et ne lance jamais une course dont l'heure de départ est dépassée.

**Tendance du matin puis pronostic final.** Toute analyse faite à plus de 100 minutes du
départ (réglable : `HYPERION_FINAL_LEAD_MIN`) est enregistrée et envoyée comme **tendance**
(`provisoire: true`, avertissement « TENDANCE DU MATIN »). Le run du matin la publie tout de
suite, puis attend l'heure optimale (départ − 90 min) et publie le **pronostic final**, qui
remplace la tendance (`remplace_tendance: true`). Règles de stockage : une tendance n'écrase
jamais rien ; un final remplace une tendance mais jamais un autre final ; une analyse tardive
(`apres_course`) ne remplace jamais un pronostic d'avant-course. Les runs qui attendent ont
leur propre groupe de concurrence (`hyperion-attente`) : ils ne bloquent plus les lancements
manuels ni les évaluations. L'application doit afficher « tendance » ou « final » d'après le
champ `provisoire`. L'attente de l'heure optimale se règle sur le départ de la course
**réellement analysée** (enregistrement du jour), pas sur le Quinté PMU : le 04/12/2026, la
course du journal était Vincennes nocturne (19h15 UTC) alors que le Quinté partait plus tôt.

Une analyse tournée après le départ de la course (ou après la clôture LONAB)
est enregistrée marquée `apres_course`, avec avertissement, et **exclue des
statistiques** ; le statut de la journée est tracé dans `data/status.json`.

Chaque analyse contient désormais `conseiller_tickets.status` (`jouer`,
`abstention` ou `indéterminé`) et, lorsqu'une mise est autorisée, un unique
`decision_ticket`. L'évaluation du soir conserve séparément la mise, le gain,
le net et la rentabilité. Un ticket peut être reconnu gagnant par l'arrivée
sans que son gain soit calculable : un montant n'est accepté que s'il provient
d'un rapport officiel LONAB identifié.
Depuis le correctif du 02/12, `scripts/attendre_cloture.py` **refuse de lancer
l'analyse une fois le Quinté parti** (code de sortie 2, job en échec, message
explicite) : un cron retardé ne peut plus produire d'analyse `apres_course`.
Déverrouillage volontaire : `HYPERION_ANALYSE_APRES_DEPART=1` (ou l'input
`apres_depart` du lancement manuel). En cas de doute (programme PMU illisible,
pas de Quinté), l'analyse part toujours immédiatement — le garde-fu ne bloque
que sur un départ constaté.

L’envoi des rapports Telegram est **actif par défaut** pour les lancements
manuels et planifiés. Dans le formulaire manuel, choisir `Réel` pour analyser
une course réelle et recevoir le rapport ; c’est la valeur par défaut. Le choix
`Simulation` est réservé aux essais sans envoi Telegram. Si Telegram refuse
l’envoi, le workflow est marqué en échec au lieu de présenter l’analyse comme
correctement livrée.

**Vérification avant envoi ?** Aucune vérification ne bloque un envoi : il
n’existe pas de porte de confirmation humaine. `Delivery.auto_validate`
fournit une checklist d’auto-validation **consultative** (avertissement) qui
vérifie que le rapport porte les traces réelles des étapes du pipeline — la
relecture finale reste la responsabilité de l’opérateur.

**Secrets à renseigner** (Settings → Secrets and variables → Actions) :

| Secret | Rôle |
|---|---|
| `HYPERION_TELEGRAM_TOKEN` / `HYPERION_TELEGRAM_CHAT_ID` | livraison Telegram (gratuit) |
| `HYPERION_SMTP_HOST` / `_USER` / `_PASSWORD` | livraison email Gmail (mot de passe d'application) |
| `HYPERION_MAIL_FROM` / `HYPERION_MAIL_TO` | expéditeur / destinataires |
| `HYPERION_LONAB_URL` | URL du journal officiel du jour |
| `HYPERION_GEMINI_KEYS` | clés API Gemini (optionnel, rotation automatique) |
| `HYPERION_EXTERNAL_URLS` | *optionnel* — surcharge le registre intégré (voir ci-dessous) pour une ou plusieurs sources |

Voir [`.env.example`](.env.example) pour la liste complète. **Aucune clé n'est
codée en dur** : tout passe par l'environnement.

---

## Format d'entrée

Deux chemins, du plus simple au plus automatique :

**1. Journal structuré (recommandé, reproductible).** Un JSON décrivant la
course — voir `data/samples/journal_2026-09-20.json`. C'est le chemin utilisé
par les tests et par l'exploitation manuelle.

**2. Journal PDF officiel.** Renseigner `HYPERION_LONAB_URL`. Le scraper
télécharge le PDF, en extrait le texte et l'analyse. Les expressions de
reconnaissance des partants sont surchargeables — **le rendu exact d'un PDF
LONAB doit être validé sur un vrai document**. En cas d'échec, le pipeline
bascule automatiquement sur le provider JSON de secours.

Pour une course réelle sans fichier `panel_YYYY-MM-DD.json`, le chemin `--auto`
consulte désormais un **registre intégré** des 12 sources de référence
(`hyperion/external_registry.py`) — aucune variable à renseigner. Pour chaque
source, deux cas :
- **URL directe** (Genybet, Equidia, Canal Turf, Turfomania, ZEturf) : une
  adresse fixe ou construite à partir de la date/hippodrome/nom déjà connus.
- **Découverte par domaine** (les 7 autres) : une recherche publique sans clé
  API, restreinte au domaine officiel de la source quand il est confirmé.

`HYPERION_EXTERNAL_URLS` reste disponible pour **surcharger** une source
précise du registre (ex. une URL plus fiable trouvée depuis), au même format
qu'avant : `{"Equidia":"https://exemple.test/{date}"}`.

Une source sans URL exploitable (recherche vide, page bloquée, domaine non
confirmé) est conservée dans `failed_sources` avec sa raison exacte ; aucune
sélection n'est fabriquée. Le workflow utilise automatiquement le panel daté
lorsqu'il est présent.

Quand une page contient des blocs étiquetés (« Bases : 3 - 13 - 14 »,
« Belles chances : 4 - 9 - 7 - 10 - 8 »), elle fournit un vrai pronostic,
extracté par `hyperion/external_picks.py`. En dernier recours, Gemini
(recherche web activée) est interrogé pour retrouver ces blocs, et sa réponse
est **validée contre les partants du jour** avant d'être comptée — une
sélection non vérifiable n'est jamais fabriquée.

Dans les deux cas, le parseur **n'invente jamais** une valeur manquante : toute
ligne non reconnue est rapportée plutôt que devinée.

### Analyser une course française choisie

Le mode expérimental `run-race` est indépendant de `Analyse quotidienne` et du
secours `run-pmu`. Il sélectionne exactement une course du programme PMU par
sa référence `R{réunion}C{course}`. La date du jour UTC est utilisée si
`--date` n'est pas fournie ; elle peut toujours être imposée pour une course
passée ou future :

```bash
python -m hyperion.cli run-race --race R1C3
python -m hyperion.cli run-race --date 2026-12-04 --race R1C3 --store
```

La sélection refuse une référence incomplète, une réunion inexistante ou une
course absente à la date demandée : le système ne bascule jamais silencieusement
vers une autre date. Le workflow GitHub séparé **Analyse manuelle d'une course**
permet le même appel avec `workflow_dispatch`, avec `R1C3` obligatoire et une
date vide signifiant aujourd'hui. Le mode `simulation` est proposé par défaut
pour tester sans envoi Telegram/Gmail ; `réel` active les livraisons configurées.

---

## Principes de conception

1. **On n'estime jamais une donnée absente.** Une dimension non déterminée vaut
   `None` et ses poids sont redistribués — pas de valeur inventée.
2. **La cote n'entre jamais dans le score de compétitivité.** Le marché est
   comparé, jamais mélangé.
3. **Mieux vaut aucune donnée qu'une donnée inventée.** Une source externe
   sous 60 % de partants retrouvés est déclarée non exploitable.
4. **Un indice de confiance ne se présente jamais seul.** Il vient toujours
   avec sa justification et la liste des données manquantes.
5. **Aucune modification sans non-régression.** Le labo Ouroboros teste en mode
   shadow, par protocole glissant sans fuite de données, avant tout déploiement.

---

## Stack

Python 3.11+ · NumPy · requests · BeautifulSoup · pytest · GitHub Actions
Aucune dépendance payante, aucun service externe obligatoire.

## Licence

MIT
