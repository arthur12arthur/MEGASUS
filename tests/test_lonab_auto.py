import datetime as dt

import pytest

from hyperion.config import Settings
from hyperion.ingestion import IngestionError
from hyperion import lonab_auto as la

PAGE1 = """<table><tr class="odd"><td class="views-field-title">journal hippique PMU'B du 25 septembre 2026</td>
<td><a href="/sites/default/files/j25.pdf">Télécharger</a></td></tr>
<tr><td class="views-field-title">journal hippique PMU'B du 24 septembre 2026</td>
<td><a href="/sites/default/files/j24.pdf">Télécharger</a></td></tr></table>
<a rel="next" href="/fr/programme-pmub?page=1">suivant</a>"""
PAGE2 = """<table><tr><td class="views-field-title">journal hippique PMU'B du 20 septembre 2026</td>
<td><a href="/sites/default/files/j20.pdf">Télécharger</a></td></tr></table>"""

TEXT = """Prix de la Basse Automne - Compiègne - Plat
 1 NATIONAL STAR      M. GUYON   15 000     4.5/1
 2 MAJOR OAK          C. DEMURO  8 200      12/1
 3 SWEET CHOP         H. BOUTIN  0          --
"""


class Resp:
    def __init__(self, text="", content=b""):
        self.text, self.content = text, content
    def raise_for_status(self):
        pass


class Sess:
    def __init__(self):
        self.calls = []
    def get(self, url, timeout=0):
        self.calls.append(url)
        if url.endswith("programme-pmub"):
            return Resp(PAGE1)
        if url.endswith("page=1"):
            return Resp(PAGE2)
        return Resp(content=b"%PDF")


def test_date_exacte_pas_premier_pdf():
    link = la.find_journal_link(PAGE1, dt.date(2026, 9, 24))
    assert link.pdf_url.endswith("j24.pdf")


def test_lien_pdf_doublement_encode_est_normalise():
    html = PAGE1.replace("j24.pdf", "JH_PMU%2527B_DU_24-09-2026.pdf")
    link = la.find_journal_link(html, dt.date(2026, 9, 24))
    assert "%2527" not in link.pdf_url and "%27" in link.pdf_url


def test_suit_la_pagination():
    prov = la.LonabAutoProvider(Settings(), session=Sess())
    assert prov.locate(dt.date(2026, 9, 20)).pdf_url.endswith("j20.pdf")


def test_journal_absent_est_signale():
    prov = la.LonabAutoProvider(Settings(), session=Sess())
    with pytest.raises(IngestionError):
        prov.locate(dt.date(2026, 9, 1))


def test_partants_reels_sans_invention():
    horses, unparsed = la.parse_real_horses(TEXT)
    assert [h.number for h in horses] == [1, 2]
    assert horses[0].odds_pdf == 4.5 and horses[0].gains == 15000
    assert horses[0].name.startswith("NATIONAL STAR")
    assert any("SWEET CHOP" in u for u in unparsed)  # cote absente : rapportée, pas devinée


def test_gains_groupes_du_pdf_reel_ne_sont_pas_tronques():
    row = (
        "01 KOHAKOU            H.BOUTIN          S.GAVILAN       "
        "HA.FER. MARQUES H.3   7   60.KG 1.1.3.9.3 58 716 31/1 33/1"
    )
    horses, _ = la.parse_real_horses(row)
    assert len(horses) == 1
    assert horses[0].name == "KOHAKOU"
    assert horses[0].gains == 58716
    assert horses[0].odds_pdf == 31


def test_fetch_de_bout_en_bout(monkeypatch):
    monkeypatch.setattr(la, "_pdf_text", lambda payload: TEXT)
    race = la.LonabAutoProvider(Settings(), session=Sess()).fetch(dt.date(2026, 9, 24))
    assert len(race.horses) == 2 and race.meta.source_url.endswith("j24.pdf")


def test_entete_pdf_reel_est_tracee():
    text = "COMPIEGNE - PRIX DE LA BASSE AUTOMNE\n16 CONCURRENTS - 1ère COURSE"
    header = la._REAL_HEADER.search(text)
    number = la._REAL_RACE_NUMBER.search(text)
    assert header and header.group("place") == "COMPIEGNE"
    assert header.group("name") == "PRIX DE LA BASSE AUTOMNE"
    assert number and number.group("number") == "1"


def test_provider_sans_url_utilise_automatique(monkeypatch):
    from hyperion.ingestion import LonabProvider
    monkeypatch.setattr(la.LonabAutoProvider, "fetch", lambda self, d=None: "AUTO")
    s = Settings(); s.lonab_url = None
    assert LonabProvider(s).fetch(dt.date(2026, 9, 24)) == "AUTO"


def test_cli_auto_utilise_le_journal_reel(monkeypatch, capsys, tmp_path):
    from hyperion import cli
    from hyperion.models import Race, RaceMeta

    monkeypatch.setenv("HYPERION_RUNS_DIR", str(tmp_path))
    horses, _ = la.parse_real_horses(TEXT + " 4 ZEUS DU BOCAGE  P. MARTIN  9 000   7/1\n")
    race = Race(meta=RaceMeta(operator="LONAB", country="Burkina Faso",
                              date=dt.date(2026, 9, 24), source_url="x.pdf"),
                horses=horses, race_id="reel-20260924")
    monkeypatch.setattr(la.LonabAutoProvider, "fetch", lambda self, d=None: race)
    panel = tmp_path / "panel.json"
    panel.write_text("{}", encoding="utf-8")  # panel vide : aucun accès réseau dans le test
    code = cli.main(["run", "--auto", "--panel", str(panel), "--store"])
    assert code == 0


def test_cli_run_sans_input_ni_auto_refuse():
    from hyperion import cli
    assert cli.main(["run"]) == 2
