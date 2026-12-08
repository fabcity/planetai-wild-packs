"""China's official air stations for one city, from the national monitoring centre's public live page.

CNEMC (China National Environmental Monitoring Centre, 中国环境监测总站) publishes every city's stations each hour:
PM2.5, PM10, O3, NO2, SO2, CO and China's AQI, with each station's coordinates. The page's own data call answers
with no key, but only to a request that looks like a browser, so the pack sends a browser's user-agent.

The call carries no licence and no terms. The readings stay on the node: every channel is `private` (channels.yml).

One call every 30 minutes (the stations publish hourly), stamped in PACK_OUT because the node re-imports this module
on every poll. Three kinds of sensor come out of it:
  cnemc-<StationCode>   each station of the city, as published
  cnemc-nearest         the station nearest this node within CNEMC_RADIUS_KM, under one id the page can name
  cnemc-city            the middle of the city's stations this hour, counting '<3' as below 3
All are `kind: portal`, `scale: region`: a government station kilometres away is not the house's air, and kept out
of the room, yard and ring medians it shows as itself.
"""
import logging
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("planetai.pack.cnemc")

URL = "https://air.cnemc.cn:18007/CityData/GetAQIDataPublishLive"
SOURCE = "cnemc"
PREFIX = "cnemc-"
HEADERS = {"user-agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
CST = timezone(timedelta(hours=8))
EVERY_S, RETRY_S = 1800, 600
ATTRIBUTION = "China National Environmental Monitoring Centre (中国环境监测总站), air.cnemc.cn"

# NODE_CITY -> the city's name as the page asks for it. CNEMC_CITY wins when it is set.
CITIES = {"shenzhen": "深圳市", "shanghai": "上海市", "beijing": "北京市", "guangzhou": "广州市", "hangzhou": "杭州市",
          "chengdu": "成都市", "wuhan": "武汉市", "xian": "西安市", "nanjing": "南京市", "chongqing": "重庆市"}

# field -> metric. Units as published: µg/m³ except CO, mg/m³ (channels.yml says which).
FIELDS = {"PM2_5": "pm25", "PM10": "pm10", "O3": "o3", "O3_8h": "o3_8h", "NO2": "no2", "SO2": "so2", "CO": "co",
          "AQI": "aqi_cn"}
CITY_METRICS = ("pm25", "pm10", "o3", "no2", "aqi_cn")


def city() -> str:
    c = os.getenv("CNEMC_CITY", "").strip()
    return c or CITIES.get(os.getenv("NODE_CITY", "").strip().lower(), "")


def _num(v):
    """A published value, or None. '—' is no reading; '<3' is below what the analyser can tell apart, stored as
    nothing rather than as 3, which would be a number the station never gave."""
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _bounded(v):
    """(value, below) for ranking: '<3' is (3, True), a number is (n, False), '—' is None."""
    t = str(v).strip()
    if t.startswith("<"):
        n = _num(t[1:])
        return None if n is None else (n, True)
    n = _num(t)
    return None if n is None else (n, False)


def _km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


def _middle(lat, lon):
    """The middle of the node's res-8 cell: a stored distance is measured from there, never from the house."""
    for p in ("/app", str(Path(__file__).resolve().parents[2] / "app")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import ground  # noqa: PLC0415; the node's own
    return ground.middle(lat, lon)


def _sensor(sid, name, lat, lon, meta):
    return {"sensor_id": sid, "source": SOURCE, "name": name, "lat": lat, "lon": lon, "indoor": False, "local": False,
            "kind": "portal", "scale": "region", "cadence": "PT1H",
            "meta": {**meta, "licence": "none published; kept on this node", "attribution": ATTRIBUTION}}


def rows(stations: list, node: tuple | None, radius_km: float):
    """(sensors, readings) from the page's answer. `node` is the middle of the node's cell, or None."""
    sensors, readings, near, hour, kept = [], [], None, None, []
    for s in stations:
        code = str(s.get("StationCode") or "").strip()
        lat, lon = _num(s.get("Latitude")), _num(s.get("Longitude"))
        try:
            ts = datetime.fromisoformat(str(s.get("TimePoint"))).replace(tzinfo=CST).astimezone(timezone.utc)
        except ValueError:
            continue
        if not code or lat is None or lon is None:
            continue
        sid = PREFIX + code
        kept.append((ts, s))
        dist = _km(*node, lat, lon) if node else None      # ranked and limited unrounded; stored whole
        km = round(dist) if dist is not None else None
        sensors.append(_sensor(sid, f"{s.get('PositionName')} ({s.get('Area')}), CNEMC", lat, lon,
                               {"station": code, "name_zh": s.get("PositionName"), "city": s.get("Area"),
                                "quality": s.get("Quality"), "primary": s.get("PrimaryPollutant"), "km": km}))
        got = {m: _num(s.get(f)) for f, m in FIELDS.items()}
        readings += [(ts, sid, m, v) for m, v in got.items() if v is not None]
        if dist is not None and dist <= radius_km and (near is None or dist < near[0]):
            near = (dist, s, ts, got)
        hour = max(hour or ts, ts)
    if near:
        dist, s, ts, got = near
        km = round(dist)
        sensors.append(_sensor(PREFIX + "nearest", f"Nearest official air station: {s.get('PositionName')}, CNEMC",
                               _num(s.get("Latitude")), _num(s.get("Longitude")),
                               {"station": s.get("StationCode"), "name_zh": s.get("PositionName"), "km": km}))
        readings += [(ts, PREFIX + "nearest", m, v) for m, v in got.items() if v is not None]
    if hour:
        # The city's middle, counting a station that published '<3' as below 3, not as missing: in clean air most
        # of them do, and dropping them would put the middle among the few dirtier ones. When the middle itself is
        # one of those, the city is stored as nothing for that metric and its meta says "below <bound>".
        latest = [s for ts, s in kept if ts == hour]
        city_rows, below = [], {}
        for m in CITY_METRICS:
            f = next(k for k, v in FIELDS.items() if v == m)
            vals = sorted(v for v in (_bounded(s.get(f)) for s in latest) if v is not None)
            if not vals:
                continue
            lo, hi = vals[(len(vals) - 1) // 2], vals[len(vals) // 2]     # the same one when the count is odd
            mid = ((lo[0] + hi[0]) / 2, lo[1] or hi[1])     # a middle that leans on a '<' value is only a bound
            if mid[1]:
                below[m] = f"<{mid[0]:g}"
            else:
                city_rows.append((hour, PREFIX + "city", m, round(mid[0], 1)))
        if city_rows or below:
            sensors.append(_sensor(PREFIX + "city", f"{stations[0].get('Area')}: middle of {len(latest)} official stations, CNEMC",
                                   None, None, {"stations": len(latest), "city": stations[0].get("Area"), "below": below}))
            readings += city_rows
    return sensors, readings


def _stamp() -> Path:
    return Path(os.getenv("PACK_OUT", "/app/out")) / "cnemc.next"


def _due() -> bool:
    f = _stamp()
    return not f.is_file() or time.time() >= f.stat().st_mtime


def _next(seconds: float) -> None:
    """The stamp's mtime is when the call is next due."""
    f = _stamp()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()
    t = time.time() + seconds
    os.utime(f, (t, t))


def fetch(hc):
    """Contract: (sensors, readings). Stamped before asking, so a page that is slow or down is asked again after
    RETRY_S, not on the next poll. A failure logs and stores nothing: the page being down is never an alert."""
    name = city()
    if not name:
        log.info("cnemc: set CNEMC_CITY (the city as CNEMC names it, e.g. 深圳市) or NODE_CITY to a city the pack knows")
        return [], []
    if not _due():
        return [], []
    _next(RETRY_S)
    try:
        r = hc.get(URL, params={"cityName": name}, headers=HEADERS, timeout=30)
        r.raise_for_status()
        stations = r.json()
    except Exception as e:  # noqa: BLE001
        log.warning("cnemc: %s not fetched (%s: %s)", name, type(e).__name__, e)
        return [], []
    if not isinstance(stations, list) or not stations:
        log.info("cnemc: no stations for %s; is the name as CNEMC writes it (with 市)?", name)
        _next(EVERY_S)
        return [], []
    _next(EVERY_S)
    lat, lon = os.getenv("NODE_LAT"), os.getenv("NODE_LON")
    node = _middle(float(lat), float(lon)) if lat and lon else None
    sensors, readings = rows(stations, node, float(os.getenv("CNEMC_RADIUS_KM", "15") or 15))
    if not sensors:
        log.warning("cnemc: %d stations answered for %s and none could be read (no code, place or time): "
                    "has the page changed its fields?", len(stations), name)
    return sensors, readings
