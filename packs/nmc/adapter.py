"""One Chinese city's national weather station, its official forecast and its warnings, from the public pages of the
National Meteorological Centre of the China Meteorological Administration (中央气象台, nmc.cn).

Two calls, each with a browser's user-agent and nmc.cn as the referrer, because the pages' data calls answer nothing
else. Neither carries a licence or terms, so every channel is `private` (channels.yml).

  /rest/weather?stationid=<code>   every 30 minutes: the station's last 24 hourly observations, the seven-day forecast
                                   and the city's air index. The hours go in as readings; the forecast becomes the
                                   pack's line in Next days (tomorrow and the day after).
  /rest/findAlarm?province=<p>     every 30 minutes: the warnings in force in the station's province, of which the
                                   pack keeps the ones that name the station's city.

The node re-imports this module on every poll, so each call is throttled by a stamp in PACK_OUT. The station is
kilometres from the house and the pages give no coordinates for it, so its sensor is `kind: portal`, `scale: region`,
with no place: out of the room, yard and ring medians, shown as itself.
"""
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("planetai.pack.nmc")

BASE = "http://www.nmc.cn/rest"
SOURCE = "nmc"
SID = "nmc"
HEADERS = {"user-agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
           "referer": "http://www.nmc.cn/"}
CST = timezone(timedelta(hours=8))
EVERY_S, RETRY_S = 1800, 600
ATTRIBUTION = "National Meteorological Centre, China Meteorological Administration (中央气象台), nmc.cn"
MISSING = 9999.0

# NODE_CITY -> the station code nmc.cn uses for that city (from /rest/province/<code>). NMC_STATION wins when set.
STATIONS = {"shenzhen": "AhpEU", "shanghai": "WwcJd", "beijing": "Wqsps", "guangzhou": "DwzZf"}

# passedchart field -> (node metric, factor). Pressure to kPa and wind to km/h, as bmkg-synop and the node's sensors.
HOURLY = {"temperature": ("temp", 1), "humidity": ("humidity", 1), "pressure": ("pressure", 0.1),
          "windSpeed": ("wind_speed", 3.6), "windDirection": ("wind_direction", 1), "rain1h": ("rainfall_1h", 1)}

# The forecast's weather words, in the three languages the page speaks. A word not here is left in Chinese.
WEATHER = {
    "晴": ("clear", "despejado", "cerah"), "多云": ("cloudy", "nublado", "berawan"), "阴": ("overcast", "cubierto", "mendung"),
    "阵雨": ("showers", "chubascos", "hujan lokal"), "雷阵雨": ("thunder showers", "tormentas", "hujan petir"),
    "小雨": ("light rain", "lluvia débil", "hujan ringan"), "中雨": ("rain", "lluvia", "hujan sedang"),
    "大雨": ("heavy rain", "lluvia fuerte", "hujan lebat"), "暴雨": ("rainstorm", "aguacero", "hujan sangat lebat"),
    "大暴雨": ("severe rainstorm", "aguacero muy fuerte", "hujan ekstrem"), "雨夹雪": ("sleet", "aguanieve", "hujan es"),
    "小雪": ("light snow", "nieve débil", "salju ringan"), "中雪": ("snow", "nieve", "salju"),
    "大雪": ("heavy snow", "nieve fuerte", "salju lebat"), "雾": ("fog", "niebla", "kabut"), "霾": ("haze", "calima", "kabut asap"),
    "扬沙": ("blowing sand", "arena en suspensión", "pasir terbang"), "浮尘": ("dust", "polvo", "debu"),
}
LOCALES = ("en", "es", "id")
# Warning colours, lowest to highest, and the hazards the national centre names most often.
LEVELS = {"蓝色": 1, "黄色": 2, "橙色": 3, "红色": 4}
LEVEL_WORDS = {1: ("blue", "azul", "biru"), 2: ("yellow", "amarilla", "kuning"), 3: ("orange", "naranja", "oranye"),
               4: ("red", "roja", "merah")}
HAZARDS = {"台风": "typhoon", "暴雨": "rainstorm", "大风": "gale", "高温": "heat", "雷电": "lightning", "雷暴大风": "thunderstorm gale",
           "冰雹": "hail", "大雾": "fog", "霾": "haze", "寒潮": "cold wave", "道路结冰": "road ice", "干旱": "drought",
           "森林火险": "forest fire", "暴雪": "snowstorm", "霜冻": "frost"}


def station() -> str:
    s = os.getenv("NMC_STATION", "").strip()
    return s or STATIONS.get(os.getenv("NODE_CITY", "").strip().lower(), "")


def _cst(s: str):
    try:
        return datetime.strptime(s.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=CST).astimezone(timezone.utc)
    except (AttributeError, ValueError):
        return None


def hours(data: dict) -> list:
    """The station's hourly observations, (ts, sid, metric, value). 9999 is the page's word for none."""
    out = []
    for h in data.get("passedchart") or []:
        ts = _cst(h.get("time"))
        if ts is None:
            continue
        for field, (metric, k) in HOURLY.items():
            v = h.get(field)
            if isinstance(v, (int, float)) and v != MISSING:
                out.append((ts, SID, metric, round(v * k, 2)))
    return out


def _word(zh: str, i: int) -> str:
    return WEATHER.get(zh, (zh,) * 3)[i] if zh else ""


def ahead(data: dict, today) -> dict:
    """`ahead_<locale>_d1` and `_d2`: tomorrow and the day after, as the national centre forecasts them for the city.
    The day's weather, the night's when it differs, the low and high, and the day's rain when it gives one."""
    days = {d.get("date"): d for d in ((data.get("predict") or {}).get("detail") or [])}
    out = {}
    for n in (1, 2):
        d = days.get((today + timedelta(days=n)).isoformat())
        if not d:
            continue
        day, night = (d.get("day") or {}).get("weather") or {}, (d.get("night") or {}).get("weather") or {}
        temps = sorted(int(t) for t in (day.get("temperature"), night.get("temperature"))
                       if str(t or "").lstrip("-").isdigit() and str(t) != "9999")
        rain = d.get("precipitation")
        for i, loc in enumerate(LOCALES):
            w = _word(day.get("info"), i) if day.get("info") not in (None, "9999") else ""
            nw = _word(night.get("info"), i) if night.get("info") not in (None, "9999") else ""
            if nw and nw != w:
                w = f"{w}, {('then', 'luego', 'lalu')[i]} {nw}" if w else nw
            parts = [w] if w else []
            if temps:
                parts.append(f"{temps[0]}–{temps[-1]} °C" if len(temps) > 1 else f"{temps[0]} °C")
            if isinstance(rain, (int, float)) and rain != MISSING and rain > 0:
                parts.append(f"{rain:g} mm")
            if parts:
                out[f"ahead_{loc}_d{n}"] = " · ".join(parts) + " (NMC)"
    return out


def warnings(alarms: list, city: str) -> tuple[list, int]:
    """The warnings in force that name the station's city: ([{title, en, level, issued}], highest level, 0 for none)."""
    kept = []
    for a in alarms or []:
        title = a.get("title") or ""
        if not city or city not in title:
            continue
        level = next((v for k, v in LEVELS.items() if k in title), 0)
        hazard = next((HAZARDS[k] for k in sorted(HAZARDS, key=len, reverse=True) if k in title), "weather")
        m = re.match(r"(.+?)气象台", title)
        en = f"{LEVEL_WORDS[level][0]} {hazard} warning" if level else f"{hazard} warning"
        kept.append({"title": title, "en": f"{en}, {m.group(1) if m else city}", "level": level,
                     "issued": a.get("issuetime")})
    return kept, max((k["level"] for k in kept), default=0)


def _sensor(real: dict, meta: dict) -> dict:
    st = real.get("station") or {}
    return {"sensor_id": SID, "source": SOURCE, "name": f"{st.get('city') or 'NMC'} national weather station (NMC)",
            "lat": None, "lon": None, "indoor": False, "local": False, "kind": "portal", "scale": "region",
            "cadence": "PT1H",
            "meta": {"station": st.get("code"), "province": st.get("province"), "city": st.get("city"),
                     "url": f"http://www.nmc.cn{st.get('url') or ''}", "licence": "none published; kept on this node",
                     "attribution": ATTRIBUTION, **meta}}


def _stamp(name: str) -> Path:
    return Path(os.getenv("PACK_OUT", "/app/out")) / f"nmc.{name}.next"


def _due(name: str) -> bool:
    f = _stamp(name)
    return not f.is_file() or time.time() >= f.stat().st_mtime


def _next(name: str, seconds: float) -> None:
    """The stamp's mtime is when the call is next due."""
    f = _stamp(name)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()
    t = time.time() + seconds
    os.utime(f, (t, t))


def _get(hc, name: str, path: str, params: dict):
    """One throttled call. Stamped before asking, so a page that is slow or down is asked again after RETRY_S, not on
    the next poll. A failure logs and returns None: someone else's page being down is never an alert."""
    if not _due(name):
        return None
    _next(name, RETRY_S)
    try:
        r = hc.get(f"{BASE}{path}", params=params, headers=HEADERS, timeout=20)
        r.raise_for_status()
        data = r.json().get("data")
    except Exception as e:  # noqa: BLE001
        log.warning("nmc: %s failed (%s: %s)", path, type(e).__name__, e)
        return None
    _next(name, EVERY_S)
    return data


def _saved() -> Path:
    return Path(os.getenv("PACK_OUT", "/app/out")) / "nmc.sensor.json"


def _save(sensor: dict) -> None:
    """The last sensor the weather call made, whole, so a warnings call between two weather calls knows the station's
    province and city and hands the node the same sensor back, its Next days line included."""
    import json
    f = _saved()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(sensor, ensure_ascii=False))
    tmp.replace(f)


def _load() -> dict | None:
    import json
    try:
        return json.loads(_saved().read_text())
    except (OSError, ValueError):
        return None


def fetch(hc):
    """Contract: (sensors, readings). The weather and the warnings keep their own clocks: a warnings call that failed
    is asked again after RETRY_S even while the weather waits its 30 minutes. A failed warnings call stores nothing;
    one that answered with none stores 0."""
    code = station()
    if not code:
        log.info("nmc: set NMC_STATION (the code nmc.cn gives the city, e.g. AhpEU for Shenzhen) or NODE_CITY")
        return [], []
    readings, sensor = [], None
    data = _get(hc, "weather", "/weather", {"stationid": code})
    if data and data.get("real"):
        now = datetime.now(CST)
        sensor = _sensor(data["real"], {"fetched": now.isoformat(timespec="minutes"), "asked": code,
                                        **ahead(data, now.date())})
        readings = hours(data)
    else:
        sensor = _load()
        if sensor and sensor["meta"].get("asked") != code:
            sensor = None                                   # NMC_STATION changed since: wait for its own weather
    if sensor is None:
        return [], []
    meta = sensor["meta"]
    alarms = _get(hc, "alarms", "/findAlarm", {"pageNo": 1, "pageSize": 100, "signaltype": "", "signallevel": "",
                                               "province": meta.get("province") or ""})
    if alarms is not None:
        kept, top = warnings(((alarms.get("page") or {}).get("list")), meta.get("city") or "")
        meta["warnings"] = kept
        # stamped to the second: two polls in one hour are two rows, so a warning that rises or clears shows at once
        at = datetime.now(timezone.utc).replace(microsecond=0)
        readings += [(at, SID, "warnings", float(len(kept))), (at, SID, "warning_level", float(top))]
    elif not data:
        return [], []                                       # neither call ran: nothing new to hand the node
    elif (prev := _load()) and "warnings" in prev["meta"]:
        meta["warnings"] = prev["meta"]["warnings"]         # the weather is new, the warnings are the last ones heard
    _save(sensor)
    return [sensor], readings
