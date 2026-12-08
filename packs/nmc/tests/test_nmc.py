"""nmc against answers shaped like nmc.cn's own (field names as of 8 Dec 2026). The values are made up: the pages
publish no licence, so none of their data is copied into this public repository.

Run from a node's folder: python3 packs/nmc/tests/test_nmc.py
"""
import importlib.util
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("nmc_adapter", HERE.parent / "adapter.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


def day(d, info_day, t_day, info_night, t_night, rain):
    return {"date": d, "pt": "2026-12-08 08:00", "precipitation": rain,
            "day": {"weather": {"info": info_day, "img": "1", "temperature": t_day}, "wind": {}},
            "night": {"weather": {"info": info_night, "img": "1", "temperature": t_night}, "wind": {}}}


WEATHER = {"real": {"station": {"code": "XXXXX", "province": "广东省", "city": "深圳", "url": "/publish/forecast/x.html"},
                    "publish_time": "2026-12-08 08:35", "weather": {"temperature": 20.0}},
           "passedchart": [
               {"time": "2026-12-08 08:00", "temperature": 20.0, "humidity": 90.0, "pressure": 1010.0,
                "windSpeed": 2.0, "windDirection": 90.0, "rain1h": 1.5, "rain24h": 9999.0},
               {"time": "2026-12-08 07:00", "temperature": 19.5, "humidity": 9999.0, "pressure": 1010.0,
                "windSpeed": 1.0, "windDirection": 80.0, "rain1h": 0.0}],
           "predict": {"detail": [day("2026-12-08", "晴", "25", "晴", "18", 9999.0),
                                  day("2026-12-09", "大雨", "24", "雷阵雨", "17", 30.0),
                                  day("2026-12-10", "多云", "22", "多云", "15", 0.0)]}}

# hours: 08:00 in China is 00:00 UTC; pressure in kPa and wind in km/h; 9999 is nothing
rows = {(t, m): v for t, _, m, v in A.hours(WEATHER)}
t0, t1 = datetime(2026, 12, 8, 0, tzinfo=timezone.utc), datetime(2026, 12, 7, 23, tzinfo=timezone.utc)
assert rows[(t0, "temp")] == 20.0 and rows[(t0, "pressure")] == 101.0 and rows[(t0, "wind_speed")] == 7.2
assert rows[(t0, "rainfall_1h")] == 1.5 and rows[(t1, "rainfall_1h")] == 0.0
assert (t1, "humidity") not in rows, "9999 is the page's word for none"

# ahead: tomorrow and the day after, in three languages, with the night's weather when it differs
a = A.ahead(WEATHER, date(2026, 12, 8))
assert a["ahead_en_d1"] == "heavy rain, then thunder showers · 17–24 °C · 30 mm (NMC)", a
assert a["ahead_es_d1"].startswith("lluvia fuerte, luego tormentas") and a["ahead_id_d1"].startswith("hujan lebat")
assert a["ahead_en_d2"] == "cloudy · 15–22 °C (NMC)", "no rain, no rain figure"
assert "ahead_en_d3" not in a and "晴" not in str(a), "today is not a line; the day after tomorrow is the last"
# a word the pack does not know stays as the forecast wrote it
w2 = {"predict": {"detail": [day("2026-12-09", "冻雨", "1", "冻雨", "-2", 9999.0)]}}
assert A.ahead(w2, date(2026, 12, 8))["ahead_en_d1"] == "冻雨 · -2–1 °C (NMC)"

# warnings: only the ones naming the station's city, with their colour as a level
alarms = [{"title": "广东省深圳市气象台发布暴雨黄色预警信号", "issuetime": "2026/12/08 08:00"},
          {"title": "广东省深圳市气象台发布大风蓝色预警信号", "issuetime": "2026/12/08 07:00"},
          {"title": "广东省广州市气象台发布暴雨橙色预警信号", "issuetime": "2026/12/08 06:00"}]
kept, top = A.warnings(alarms, "深圳")
assert [k["level"] for k in kept] == [2, 1] and top == 2, kept
assert kept[0]["en"] == "yellow rainstorm warning, 广东省深圳市", kept[0]
assert A.warnings(alarms, "上海") == ([], 0)

# ---- fetch: the station from NODE_CITY or NMC_STATION, browser headers, each call once per 30 minutes
os.environ["PACK_OUT"] = tempfile.mkdtemp()
for k in ("NMC_STATION", "NODE_CITY"):
    os.environ.pop(k, None)


class R:
    def __init__(s, j): s.j = j
    def raise_for_status(s): pass
    def json(s): return s.j


class HC:
    def __init__(s): s.calls = []
    def get(s, url, params=None, headers=None, timeout=None):
        s.calls.append((url, params, headers))
        return R({"data": {"page": {"list": alarms}}} if url.endswith("findAlarm") else {"data": WEATHER})


hc = HC()
assert A.fetch(hc) == ([], []) and hc.calls == [], "no station: asks nothing"
os.environ["NODE_CITY"] = "Shenzhen"
sensors, readings = A.fetch(hc)
assert hc.calls[0][1] == {"stationid": "AhpEU"} and hc.calls[0][2]["referer"] == "http://www.nmc.cn/"
assert hc.calls[1][1]["province"] == "广东省", "warnings asked for the station's own province"
s = sensors[0]
assert (s["sensor_id"], s["kind"], s["scale"], s["local"], s["lat"]) == ("nmc", "portal", "region", False, None), s
assert s["meta"]["fetched"].endswith("+08:00") and len(s["meta"]["warnings"]) == 2
assert {m for _, _, m, _ in readings} >= {"temp", "warnings", "warning_level"}
assert A.fetch(hc) == ([], []) and len(hc.calls) == 2, "asked again only after 30 minutes"
os.environ["PACK_OUT"] = tempfile.mkdtemp()
os.environ["NMC_STATION"] = "WwcJd"
A.fetch(hc)
assert hc.calls[2][1] == {"stationid": "WwcJd"}, "NMC_STATION wins over NODE_CITY"


# the warnings keep their own clock: weather answers and warnings fail; ten minutes on, with the weather still
# waiting its 30, the warnings are asked again and come back with the station's sensor and its Next days line
class Flaky(HC):
    def __init__(s): super().__init__(); s.down = True
    def get(s, url, params=None, headers=None, timeout=None):
        if url.endswith("findAlarm") and s.down:
            s.calls.append((url, params, headers))
            raise OSError("blackholed")
        return super().get(url, params, headers, timeout)


os.environ["PACK_OUT"] = tempfile.mkdtemp()
os.environ["NMC_STATION"] = "AhpEU"
fl = Flaky()
s1, r1 = A.fetch(fl)
assert s1 and "warnings" not in s1[0]["meta"] and not [x for x in r1 if x[2] == "warnings"], "a failed call stores no 0"
past = datetime.now().timestamp() - 1
os.utime(A._stamp("alarms"), (past, past))                  # ten minutes later, as far as the clocks know
fl.down = False
s2, r2 = A.fetch(fl)
assert [c[0].rsplit("/", 1)[1] for c in fl.calls] == ["weather", "findAlarm", "findAlarm"], fl.calls
assert s2[0]["meta"]["ahead_en_d1"].startswith("heavy rain") and len(s2[0]["meta"]["warnings"]) == 2
assert {m for _, _, m, _ in r2} == {"warnings", "warning_level"}, "no weather rows: the weather was not asked"
# two warnings polls in one hour are two rows, not one key the node keeps the first of
import time  # noqa: E402
time.sleep(1.1)
os.utime(A._stamp("alarms"), (past, past))
_, r3 = A.fetch(fl)
assert {t for t, _, m, _ in r3 if m == "warning_level"} != {t for t, _, m, _ in r2 if m == "warning_level"}
# a weather call between warnings keeps the last warnings in the sensor's meta
os.utime(A._stamp("weather"), (past, past))
s4, _ = A.fetch(fl)
assert len(s4[0]["meta"]["warnings"]) == 2 and len(fl.calls) == 5, fl.calls


class Down:
    def get(s, *a, **k): raise OSError("blackholed")


os.environ["PACK_OUT"] = tempfile.mkdtemp()
assert A.fetch(Down()) == ([], []), "a page that is down stores nothing and raises nothing"
print("nmc: ok")
