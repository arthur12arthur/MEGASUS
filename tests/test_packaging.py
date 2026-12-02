"""Vérifications d'empaquetage : chaque sous-package du projet doit être un
package explicite (présence d'un ``__init__.py``), pas un « namespace
package » que ``setuptools.find_packages()`` ignore silencieusement."""

from __future__ import annotations

import pytest


def test_analysis_et_anomaly_sont_des_packages_explicites():
    """Sans ``__init__.py``, ``hyperion.analysis`` et ``hyperion.anomaly``
    ont ``__file__`` à ``None`` (namespace package) et une installation en
    wheel construite avec ``find_packages`` peut les omettre."""
    import hyperion.analysis
    import hyperion.anomaly

    assert hyperion.analysis.__file__ is not None
    assert hyperion.anomaly.__file__ is not None


def test_find_packages_inclut_analysis_et_anomaly():
    pytest.importorskip("setuptools")
    from setuptools import find_packages

    packages = find_packages(include=["hyperion*"])
    assert "hyperion.analysis" in packages
    assert "hyperion.anomaly" in packages