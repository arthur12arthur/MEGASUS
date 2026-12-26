import datetime as dt

from hyperion.intermediate_schedule import build_schedule


def test_seules_les_courses_francaises_et_la_nationale_sont_planifiees():
    depart = int(dt.datetime(2099, 1, 1, 14, tzinfo=dt.timezone.utc).timestamp() * 1000)
    nationale = [{"typePari": "QUINTE_PLUS", "audience": "NATIONAL"}]

    def reunion(n, pays, paris=()):
        return {"numOfficiel": n, "pays": {"code": pays}, "hippodrome": {"libelleCourt": pays},
                "courses": [{"numOrdre": 1, "heureDepart": depart, "paris": list(paris)}]}

    programme = {"programme": {"reunions": [reunion(1, "FRA"), reunion(2, "USA"), reunion(3, "GBR", nationale)]}}
    assert [c["race"] for c in build_schedule(programme, dt.date(2099, 1, 1))] == ["R1C1", "R3C1"]
