"""Sous-package d'analyse — modules 1.3 à 1.6 du pipeline.

- ``discipline`` — 1.3 DisciplineDetector (grilles de poids par discipline) ;
- ``market``     — 1.4 MarketWatch (dérive des cotes, avant filtrage) ;
- ``filter``     — 1.5 DataFilter (portillon éliminatoire) ;
- ``scorer``     — 1.6 BaseScorer (score de compétitivité 0–10).

Ce fichier marque le sous-package comme package **explicite** : sans
``__init__.py``, ``setuptools.find_packages()`` l'ignore et une installation
en wheel peut omettre ses modules.
"""