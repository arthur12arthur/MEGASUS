"""Sous-package d'anomalies — module 1.8 du pipeline.

- ``hades`` — 1.8 HADES (détection d'anomalies ; signal strictement annexe,
  jamais bloquant).

Ce fichier marque le sous-package comme package **explicite** : sans
``__init__.py``, ``setuptools.find_packages()`` l'ignore et une installation
en wheel peut omettre ses modules.
"""