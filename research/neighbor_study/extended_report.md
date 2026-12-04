# Rapport final : consensus multi-sources, voisinages, Monte Carlo et HADES
**Date :** 2026-12-03
**Branche :** `arena/ffb3c726-megasus`
**Base :** commit `a56dd30d38fd235da5f1902a927aa864eb549615` de `main`
**Statut :** étude isolée, extension des livrables `research/` uniquement.

## 1. Contexte et cahier corrigé
La mission (Cahier corrigé, 8 pages) demande d'étudier le consensus multi-sources, les voisinages numériques, les simulations Monte Carlo et le module HADES.
L'objectif est de comparer des modèles à budget de candidats égal, d'évaluer les gains incrémentaux et de conclure par l'une des quatre décisions (A/B/C/D).
La recherche est strictement expérimentale : aucun fichier de production (`hyperion/`, `data/`, `.github/`) n'est modifié.

## 2. Audit technique et données (lecture seule)
- **Modules audités :** `hyperion/consensus/montecarlo.py`, `borda.py`, `metafusion.py`, `hyperion/anomaly/hades.py`, `analysis/market.py`, `external.py`, `external_picks.py`, `external_registry.py`, `pipeline.py`, `config.py`, `confidence.py`, `decision.py`.
- **Archives :** `data/runs/` (55 runs), `data/history/` (4013 courses PMU), `data/evaluations/` (49 bilans), `data/backtest/` (rapports de validation).
- **Échantillon principal (22 courses) :**
  - Toutes les courses ont une liste officielle des partants (historique PMU) et un classement Hyperion pré-départ.
  - **Monte Carlo :** les probabilités archivées couvrent en moyenne 15,05 partants (10/22 couvrent le roster complet ; 0,73 partant officiel absent en moyenne). La calibration descriptive sur 331 couples cheval-course donne Top 5 : probabilité moyenne 0,3308 contre taux réalisé 0,3172 (Brier 0,2313, log-loss 0,6635) ; Top 3 : 0,1985 contre 0,1903 (Brier 0,1535, log-loss 0,4866). La couverture est incomplète (10/22) et les observations regroupées ne permettent pas de conclusion confirmatoire.
  - **HADES :** 72 chevaux-course signalés (17 dans le Top 5, soit 23,6 %). Les archives comportent parfois 5 ou 8 signaux sur d’anciens runs malgré le plafond actuel de trois (versions/format historique). Sur 54 runs, l’audit précédent comptait 229 signaux (140 faibles, 78 moyens, 11 forts). Aucun contrôle nul par course n’a encore été calculé.
  - **Pronostics externes :** dans les 22 runs, les 12 entrées du panel sont archivées à chaque fois. Les 5 sources exploitables dans les 16 premiers runs ont des notes « extraction par ordre d’apparition » (Genybet, Equidia, Canal Turf, Turfomania, ZEturf) ; ce ne sont pas des pronostics et elles doivent être exclues des scores et tests d’indépendance. Cinq courses (15, 20, 27, 28, 29 novembre) ont un pronostic Equidia étiqueté et horodaté pré-départ ; aucune autre source validée n’y est disponible. Le 14 novembre n’a aucun pick exploitable. Les dates `fetched_at` indiquent une récupération, pas la date initiale de publication.

## 3. Comparaisons à budget égal (unité d’inférence « course »)
### 3.1 Voisinages numériques (étude initiale étendue)
- **Échantillon principal (22 courses) :**
  - **Top 5 Hyperion :** 1,77/5 bons chevaux (intervalle nul exact 95 % : 27–43 réussites ; p unilatéral = 0,213).
  - **Voisins des rangs 1–5 (budget 111 ajouts) :** 35 bons / 111 (31,5 %) contre 34,49 attendus (31,1 %) ; p exact = 0,499.
  - **Voisins des rangs 1–10 (budget 184 ajouts) :** 60 bons / 184 (32,6 %) contre 55,53 attendus (30,2 %) ; p brut = 0,082 ; ajustement Holm sur 5 variantes = 0,409.
  - **Hybrides (2+3, 3+2, 4+1) :** aucune variante ne surpasse le Top 5 Hyperion de référence (écarts appariés : -0,273, -0,273, -0,045 ; p bilatéraux : 0,313, 0,213, 1,000).
- **Période ultérieure (1–29 nov., 12 courses, non scellée) :**
  - Top 5 Hyperion : 2,42/5 (p unilatéral = 0,002 ; p bilatéral = 0,003).
  - Voisins Top 5 : 14/62 bons (22,6 %) contre 15,50 attendus (25,0 %) ; p = 0,799.
  - Voisins Top 10 : 26/100 bons (26,0 %) contre 24,33 attendus (24,3 %) ; p = 0,282.
  - Hybride 3+2 : baisse de 0,58 bon cheval/course face au Top 5 Hyperion (p = 0,031 bilatéral sur la différence appariée).
- **Conclusion voisinage :** aucun gain robuste n'est démontré. L'excès brut du Top 10 ne survit pas à la correction de multiplicité et ne se réplique pas de façon convaincante.

### 3.2 Consensus multi-sources et fiabilité
- **Inventaire :** 12 sources déclarées dans `hyperion/external_registry.py` (5 avec URL directe, 7 par domaine).
- **Exploitation :** les 5 sources des 16 premiers runs sont des extractions par ordre d’apparition (non pronostics). Les 5 courses avec pronostic Equidia étiqueté (15, 20, 27, 28, 29 nov.) n'ont aucune autre source validée indépendante.
- **Résultat :** le consensus multi-sources indépendant n'est pas évaluable de façon robuste avec les archives présentes. Les comparaisons de paires de sources (160 comparaisons, 32 listes identiques, Jaccard moyen Top 5 = 0,644) concernent des extractions par ordre d’apparition et ne mesurent pas la dépendance entre vrais pronostics.

### 3.3 Monte Carlo et HADES (audit descriptif)
- **Monte Carlo :** Plackett–Luce échantillonné par Gumbel (5 seeds × 10 000 simulations, concentration 0,5). Stabilité : Top 3 sur ≥ 4 seeds / 5. Le classement interne combine MC, Borda (Top 3 seeds) et MetaFusion. Les résultats sont descriptifs ; aucun test d’apport incrémental à budget égal n’est possible sans reconstruire les simulations (interdit par le cahier).
- **HADES :** signaux d’anomalie (surfavorisés/sous-estimés). Les 72 signaux (23,6 % dans le Top 5) sont descriptifs. Les versions historiques (5 ou 8 signaux) compliquent l’interprétation. Aucun contrôle nul par course n’a été calculé.

### 3.4 Décision finale (cahier corrigé)
Les comparaisons à budget égal montrent que :
1. Le voisinage ne surpasse pas le hasard (p ≥ 0,082 brut, p ≥ 0,409 Holm).
2. Le consensus multi-sources indépendant est impossible à tester (sources d'ordre d'apparition exclues, 5 courses avec Equidia seul).
3. Monte Carlo et HADES sont descriptifs ; aucun gain incrémental à budget égal n’est mesurable.
4. La décision finale obligatoire est donc :
   **Résultat D : données insuffisantes pour conclure.**
   (Les données ne permettent pas de confirmer une amélioration statistiquement crédible (C) ni même une amélioration possible avec validation insuffisante (B) ; l’absence de preuve n’est pas la preuve de l’absence, mais les archives testables ne confirment aucune hypothèse.)

## 4. Axes bloqués et documentation
- **Consensus multi-sources :** absence de sources indépendantes exploitables (extractions par ordre d’apparition exclues, Equidia seul sur 5 courses).
- **Monte Carlo :** simulations non réutilisables comme observations indépendantes ; couverture incomplète (10/22) ; pas de test d’apport incrémental.
- **HADES :** signaux descriptifs (72 chevaux, 23,6 % Top 5) ; formats historiques variables (5/8 signaux) ; pas de contrôle nul par course.
- **Voisinage :** tests à budget égal (Top 5, Top 10, hybrides) non significatifs après correction de multiplicité.

## 5. Livrables produits
- `research/neighbor_study/analyze.py` : script d’analyse (étude initiale + extension).
- `research/neighbor_study/results.json` : données détaillées par course, p-values, intervalles nuls, paramètres.
- `research/neighbor_study/report.md` : rapport initial (étude des voisinages).
- `research/neighbor_study/extended_report.md` : présent document (extension aux sources, Monte Carlo, HADES, décision finale).
- `research/neighbor_study/test_analyze.py` : 8 tests isolés (réussis).
- Suite complète du dépôt : 454 tests réussis (dépendances temporaires hors dépôt).

## 6. Recommandation
La mission est achevée. Les livrables d’extension sont écrits dans `research/`. La décision finale est **Résultat D**.
Aucun commit, push ou modification de production n’a été effectué. Le répertoire `research/neighbor_study/__pycache__/` sera supprimé à la prochaine étape de nettoyage.

---
**Livrables :**
- `research/neighbor_study/extended_report.md` (ce document)
- `research/neighbor_study/results.json` (données mises à jour)
