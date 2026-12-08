"""cnemc against answers shaped like the page's own (field names as of 8 Dec 2026). The values and station names are
made up: the page publishes no licence, so none of its data is copied into this public repository.

Run from a node's folder: python3 packs/cnemc/tests/test_cnemc.py
"""
import importlib.util
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cnemc_adapter", HERE.parent / "adapter.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


def station(code, lat, lon, **kw):
    return {"StationCode": code, "PositionName": f"Station {code}", "Area": "深圳市", "Latitude": str(lat),
            "Longitude": str(lon), "TimePoint": "2026-12-08T08:00:00", "PM2_5": "10", "PM10": "20", "O3": "40",
            "O3_8h": "35", "NO2": "15", "SO2": "3", "CO": "0.6", "AQI": "28", "Quality": "优",
            "PrimaryPollutant": "—", **kw}


STATIONS = [
    station("1001A", 22.55, 114.06, PM2_5="12"),                    # ~1 km from the node
    station("1002A", 22.60, 114.20, PM2_5="<3"),                    # below what the analyser tells apart
    station("1003A", 22.80, 114.50, PM2_5="30", PM10="—"),          # ~50 km: in the city, beyond the radius
    station("bad", "", 114.0),                                      # no coordinates: left out
]
NODE = (22.5446, 114.0545)

sensors, readings = A.rows(STATIONS, NODE, 15)
ids = [s["sensor_id"] for s in sensors]
assert ids == ["cnemc-1001A", "cnemc-1002A", "cnemc-1003A", "cnemc-nearest", "cnemc-city"], ids
for s in sensors:   # someone else's station: out of the house's medians, shown as itself, never local
    assert (s["kind"], s["scale"], s["local"], s["indoor"]) == ("portal", "region", False, False), s
    assert "cnemc.cn" in s["meta"]["attribution"]

got = {(sid, m): v for _, sid, m, v in readings}
# 08:00 in China is 00:00 UTC
assert {t for t, *_ in readings} == {datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)}
assert got[("cnemc-1001A", "pm25")] == 12.0 and got[("cnemc-1001A", "co")] == 0.6 and got[("cnemc-1001A", "aqi_cn")] == 28
# '<3' and '—' are stored as nothing, not as a number the station never gave
assert ("cnemc-1002A", "pm25") not in got and ("cnemc-1003A", "pm10") not in got
assert got[("cnemc-1002A", "pm10")] == 20.0
# the nearest within 15 km, under its own id, with whole km from the cell middle it was given
near = sensors[3]
assert near["meta"]["station"] == "1001A" and near["meta"]["km"] == 1, near["meta"]
assert got[("cnemc-nearest", "pm25")] == 12.0
assert sensors[2]["meta"]["km"] > 15
# the city's middle counts '<3' as below 3, not as missing: of <3, 12 and 30 the middle is 12 (the station with no
# coordinates is not one of the city's stations here either)
assert got[("cnemc-city", "pm25")] == 12.0 and got[("cnemc-city", "pm10")] == 20.0
assert sensors[4]["meta"]["stations"] == 3 and sensors[4]["meta"]["below"] == {}
# when most stations are below detection, the city is "below 3", never the middle of the few that were not
clean = [station(f"c{i}", 22.55, 114.06, PM2_5="<3") for i in range(3)] + [station("d", 22.55, 114.06, PM2_5="9")]
s3, r3 = A.rows(clean, NODE, 15)
assert not [v for _, sid, m, v in r3 if sid == "cnemc-city" and m == "pm25"]
assert s3[-1]["meta"]["below"] == {"pm25": "<3"}, s3[-1]["meta"]
# an even count of numbers takes the mean of the two in the middle
s4, r4 = A.rows([station("a", 22.55, 114.06, PM2_5="10"), station("b", 22.55, 114.06, PM2_5="20")], NODE, 15)
assert [v for _, sid, m, v in r4 if sid == "cnemc-city" and m == "pm25"] == [15.0]

# ranked and limited on the unrounded distance: 15.4 km is beyond 15, and 0.6 km beats 1.4 km
near_mid = (22.5446, 114.0545)
s5, _ = A.rows([station("far", 22.5446 + 15.4 / 111.2, 114.0545)], near_mid, 15)
assert "cnemc-nearest" not in [x["sensor_id"] for x in s5], "15.4 km is not within 15"
s6, _ = A.rows([station("a14", 22.5446 + 1.4 / 111.2, 114.0545), station("b06", 22.5446 + 0.6 / 111.2, 114.0545)], near_mid, 15)
n6 = [x for x in s6 if x["sensor_id"] == "cnemc-nearest"][0]
assert n6["meta"]["station"] == "b06" and n6["meta"]["km"] == 1, n6["meta"]

# nothing within reach: no nearest, the stations and the city still come
s2, _ = A.rows(STATIONS, (31.23, 121.47), 15)
assert "cnemc-nearest" not in [s["sensor_id"] for s in s2]

# ---- fetch: the city from NODE_CITY or CNEMC_CITY, a browser's user-agent, one call per 30 minutes
os.environ["PACK_OUT"] = tempfile.mkdtemp()
for k in ("CNEMC_CITY", "NODE_CITY", "NODE_LAT", "NODE_LON"):
    os.environ.pop(k, None)


class R:
    def __init__(s, j): s.j = j
    def raise_for_status(s): pass
    def json(s): return s.j


class HC:
    def __init__(s, j): s.j, s.calls = j, []
    def get(s, url, params=None, headers=None, timeout=None):
        s.calls.append((url, params, headers))
        return R(s.j)


hc = HC(STATIONS)
assert A.fetch(hc) == ([], []) and hc.calls == [], "no city: asks nothing"
os.environ["NODE_CITY"] = "shenzhen"
s, r = A.fetch(hc)
assert hc.calls[0][1] == {"cityName": "深圳市"} and "Mozilla" in hc.calls[0][2]["user-agent"], hc.calls
assert len(s) == 4 and r, "no node point: stations and the city, no nearest"
assert A.fetch(hc) == ([], []) and len(hc.calls) == 1, "asked again only after 30 minutes"
os.environ["PACK_OUT"] = tempfile.mkdtemp()
os.environ["CNEMC_CITY"] = "上海市"
A.fetch(hc)
assert hc.calls[-1][1] == {"cityName": "上海市"}, "CNEMC_CITY wins over NODE_CITY"


class Down:
    def get(s, *a, **k): raise OSError("blackholed")


os.environ["PACK_OUT"] = tempfile.mkdtemp()
assert A.fetch(Down()) == ([], []), "a page that is down stores nothing and raises nothing"

# stations that answer but cannot be read are logged, not passed over in silence
import logging  # noqa: E402
seen = []
h = logging.Handler(); h.emit = lambda r: seen.append(r.getMessage())
A.log.addHandler(h)
os.environ["PACK_OUT"] = tempfile.mkdtemp()
assert A.fetch(HC([{"StationCode": "x", "Latitude": "22.5", "Longitude": "114", "Time": "renamed"}])) == ([], [])
assert any("none could be read" in m for m in seen), seen
assert A._stamp().stat().st_mtime > datetime.now().timestamp() + 500, "and is asked again in 10 minutes"
print("cnemc: ok")
