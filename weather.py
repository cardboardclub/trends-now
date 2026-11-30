"""7-day US weather for the map widget -> site/weather.json.

- Forecast: Open-Meteo on a 2-degree grid over the lower 48, summed into 3-hour steps.
  Refreshed when the published copy is 3+ hours old (the model itself updates every few hours).
- Storms: grid cells that cross heavy-rain / heavy-snow / high-wind / thunderstorm thresholds,
  joined into systems per Pacific calendar day and ranked.
- Alerts: active National Weather Service warnings for the most disruptive event types, refreshed every run.
"""
import json
import math
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fetch import http

PUBLISHED = "https://cardboardclub.github.io/trends-now/weather.json"
PT = ZoneInfo("America/Los_Angeles")
LATS = list(range(25, 50, 2))            # 25..49
LONS = list(range(-125, -65, 2))         # -125..-67
STEP_H = 3
FORECAST_MAX_AGE = 3 * 3600
# thresholds per 3-hour step
RAIN, SNOW, GUST = 0.30, 1.0, 50          # inches, inches, mph
KEY_ALERTS = ["Tornado Warning", "Severe Thunderstorm Warning", "Flash Flood Warning", "Hurricane Warning",
              "Tropical Storm Warning", "Blizzard Warning", "Ice Storm Warning", "Winter Storm Warning",
              "High Wind Warning", "Flood Warning", "Excessive Heat Warning", "Extreme Heat Warning",
              "Red Flag Warning", "Storm Surge Warning", "Extreme Cold Warning", "Dust Storm Warning",
              "Hurricane Watch", "Tornado Watch", "Severe Thunderstorm Watch", "Winter Storm Watch", "Flood Watch"]

CITIES = [  # name, state, lat, lon
    ("Seattle", "WA", 47.6, -122.3), ("Spokane", "WA", 47.7, -117.4), ("Portland", "OR", 45.5, -122.7),
    ("Medford", "OR", 42.3, -122.9), ("Boise", "ID", 43.6, -116.2), ("San Francisco", "CA", 37.8, -122.4),
    ("Sacramento", "CA", 38.6, -121.5), ("Redding", "CA", 40.6, -122.4), ("Fresno", "CA", 36.7, -119.8),
    ("Los Angeles", "CA", 34.1, -118.2), ("San Diego", "CA", 32.7, -117.2), ("Las Vegas", "NV", 36.2, -115.1),
    ("Reno", "NV", 39.5, -119.8), ("Phoenix", "AZ", 33.4, -112.1), ("Tucson", "AZ", 32.2, -110.9),
    ("Flagstaff", "AZ", 35.2, -111.7), ("Salt Lake City", "UT", 40.8, -111.9), ("Denver", "CO", 39.7, -105.0),
    ("Grand Junction", "CO", 39.1, -108.6), ("Albuquerque", "NM", 35.1, -106.6), ("El Paso", "TX", 31.8, -106.4),
    ("Billings", "MT", 45.8, -108.5), ("Missoula", "MT", 46.9, -114.0), ("Great Falls", "MT", 47.5, -111.3),
    ("Cheyenne", "WY", 41.1, -104.8), ("Casper", "WY", 42.9, -106.3), ("Bismarck", "ND", 46.8, -100.8),
    ("Fargo", "ND", 46.9, -96.8), ("Rapid City", "SD", 44.1, -103.2), ("Sioux Falls", "SD", 43.5, -96.7),
    ("Omaha", "NE", 41.3, -96.0), ("North Platte", "NE", 41.1, -100.8), ("Wichita", "KS", 37.7, -97.3),
    ("Kansas City", "MO", 39.1, -94.6), ("Oklahoma City", "OK", 35.5, -97.5), ("Tulsa", "OK", 36.2, -96.0),
    ("Dallas", "TX", 32.8, -96.8), ("Amarillo", "TX", 35.2, -101.8), ("San Antonio", "TX", 29.4, -98.5),
    ("Houston", "TX", 29.8, -95.4), ("Corpus Christi", "TX", 27.8, -97.4), ("Midland", "TX", 32.0, -102.1),
    ("Minneapolis", "MN", 45.0, -93.3), ("Duluth", "MN", 46.8, -92.1), ("Des Moines", "IA", 41.6, -93.6),
    ("St. Louis", "MO", 38.6, -90.2), ("Little Rock", "AR", 34.7, -92.3), ("Shreveport", "LA", 32.5, -93.8),
    ("New Orleans", "LA", 30.0, -90.1), ("Jackson", "MS", 32.3, -90.2), ("Memphis", "TN", 35.1, -90.0),
    ("Nashville", "TN", 36.2, -86.8), ("Birmingham", "AL", 33.5, -86.8), ("Mobile", "AL", 30.7, -88.0),
    ("Atlanta", "GA", 33.7, -84.4), ("Savannah", "GA", 32.1, -81.1), ("Tallahassee", "FL", 30.4, -84.3),
    ("Jacksonville", "FL", 30.3, -81.7), ("Orlando", "FL", 28.5, -81.4), ("Tampa", "FL", 28.0, -82.5),
    ("Miami", "FL", 25.8, -80.2), ("Charleston", "SC", 32.8, -79.9), ("Charlotte", "NC", 35.2, -80.8),
    ("Raleigh", "NC", 35.8, -78.6), ("Richmond", "VA", 37.5, -77.4), ("Washington", "DC", 38.9, -77.0),
    ("Baltimore", "MD", 39.3, -76.6), ("Philadelphia", "PA", 40.0, -75.2), ("Pittsburgh", "PA", 40.4, -80.0),
    ("New York", "NY", 40.7, -74.0), ("Albany", "NY", 42.7, -73.8), ("Buffalo", "NY", 42.9, -78.9),
    ("Boston", "MA", 42.4, -71.1), ("Portland", "ME", 43.7, -70.3), ("Burlington", "VT", 44.5, -73.2),
    ("Cleveland", "OH", 41.5, -81.7), ("Columbus", "OH", 40.0, -83.0), ("Cincinnati", "OH", 39.1, -84.5),
    ("Detroit", "MI", 42.3, -83.0), ("Grand Rapids", "MI", 43.0, -85.7), ("Marquette", "MI", 46.5, -87.4),
    ("Chicago", "IL", 41.9, -87.6), ("Indianapolis", "IN", 39.8, -86.2), ("Louisville", "KY", 38.3, -85.8),
    ("Milwaukee", "WI", 43.0, -87.9), ("Green Bay", "WI", 44.5, -88.0), ("Charleston", "WV", 38.4, -81.6),
]


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def near(lat, lon):
    c = min(CITIES, key=lambda c: km((lat, lon), (c[2], c[3])))
    d = km((lat, lon), (c[2], c[3]))
    return f"{c[0]}, {c[1]}" if d < 160 else f"{'offshore ' if d > 350 else ''}near {c[0]}, {c[1]}"


def forecast():
    pts = [(la, lo) for la in LATS for lo in LONS]
    hourly = "precipitation,snowfall,wind_gusts_10m,weather_code"

    def chunk(i):
        sub = pts[i:i + 100]
        q = urllib.parse.urlencode({
            "latitude": ",".join(str(p[0]) for p in sub), "longitude": ",".join(str(p[1]) for p in sub),
            "hourly": hourly, "forecast_days": 7, "timezone": "GMT",
            "precipitation_unit": "inch", "wind_speed_unit": "mph"})
        for attempt in range(4):
            try:
                d = json.loads(http("https://api.open-meteo.com/v1/forecast?" + q, tries=1))
                return d if isinstance(d, list) else [d]
            except Exception as exc:
                print("  open-meteo retry", attempt + 1, str(exc)[:100])
                time.sleep(10 * (attempt + 1))
        raise RuntimeError("open-meteo failed")

    rows = []
    for i in range(0, len(pts), 100):
        rows += chunk(i)
    times = [int(datetime.fromisoformat(t).replace(tzinfo=timezone.utc).timestamp()) for t in rows[0]["hourly"]["time"]]
    n = len(times) // STEP_H
    rain, snow, gust, thunder = [], [], [], []
    for s in range(n):
        sl = slice(s * STEP_H, (s + 1) * STEP_H)
        rain.append([round(sum(x or 0 for x in r["hourly"]["precipitation"][sl]), 2) for r in rows])
        # Open-Meteo reports snowfall in inches when precipitation_unit=inch
        snow.append([round(sum(x or 0 for x in r["hourly"]["snowfall"][sl]), 1) for r in rows])
        gust.append([round(max((x or 0) for x in r["hourly"]["wind_gusts_10m"][sl])) for r in rows])
        thunder.append([1 if max((x or 0) for x in r["hourly"]["weather_code"][sl]) >= 95 else 0 for r in rows])
    return {"lats": LATS, "lons": LONS, "times": times[::STEP_H][:n], "step_h": STEP_H,
            "rain": rain, "snow": snow, "gust": gust, "thunder": thunder, "fetched": int(time.time())}


def storms(f):
    nl, nc = len(f["lats"]), len(f["lons"])
    hot = lambda s, k: (f["rain"][s][k] >= RAIN or f["snow"][s][k] >= SNOW or f["gust"][s][k] >= GUST  # noqa: E731
                        or (f["thunder"][s][k] and f["rain"][s][k] >= 0.1))
    day = [datetime.fromtimestamp(t, PT).date() for t in f["times"]]
    seen, out = set(), []
    for s0 in range(len(f["times"])):
        for k0 in range(nl * nc):
            if (s0, k0) in seen or not hot(s0, k0):
                continue
            comp, stack = [], [(s0, k0)]
            seen.add((s0, k0))
            while stack:
                s, k = stack.pop()
                comp.append((s, k))
                i, j = divmod(k, nc)
                nbrs = [(s, k - 1) if j > 0 else None, (s, k + 1) if j < nc - 1 else None,
                        (s, k - nc) if i > 0 else None, (s, k + nc) if i < nl - 1 else None,
                        (s - 1, k) if s > 0 else None, (s + 1, k) if s < len(f["times"]) - 1 else None]
                for nb in nbrs:
                    if nb and nb not in seen and day[nb[0]] == day[s0] and hot(*nb):
                        seen.add(nb)
                        stack.append(nb)
            cells = {k for _, k in comp}
            rain_tot = {k: 0.0 for k in cells}
            snow_tot = {k: 0.0 for k in cells}
            for s, k in comp:
                rain_tot[k] += f["rain"][s][k]
                snow_tot[k] += f["snow"][s][k]
            peak_s, peak_k = max(comp, key=lambda sk: f["rain"][sk[0]][sk[1]] + f["snow"][sk[0]][sk[1]] / 10
                                 + max(0, f["gust"][sk[0]][sk[1]] - 40) / 30)
            pi, pj = divmod(peak_k, nc)
            lat = sum(f["lats"][k // nc] for k in cells) / len(cells)
            lon = sum(f["lons"][k % nc] for k in cells) / len(cells)
            mr, ms = max(rain_tot.values()), max(snow_tot.values())
            mg = max(f["gust"][s][k] for s, k in comp)
            th = any(f["thunder"][s][k] for s, k in comp)
            kinds = [x for x, ok in (("snow", ms >= 2), ("rain", mr >= 0.5), ("wind", mg >= GUST), ("thunder", th)) if ok]
            if not kinds:
                continue
            score = mr * 2 + ms / 3 + max(0, mg - 45) / 10 + (1.5 if th else 0) + len(cells) / 20
            if near(f["lats"][pi], f["lons"][pj]).startswith("offshore"):
                score *= 0.6  # open-water systems matter less than ones over land
            out.append({"start": f["times"][min(s for s, _ in comp)], "end": f["times"][max(s for s, _ in comp)] + STEP_H * 3600,
                        "peak": f["times"][peak_s], "lat": round(lat, 1), "lon": round(lon, 1),
                        "plat": f["lats"][pi], "plon": f["lons"][pj], "cells": sorted(cells),
                        "where": near(f["lats"][pi], f["lons"][pj]), "rain": round(mr, 2), "snow": round(ms, 1),
                        "gust": mg, "thunder": th, "kinds": kinds, "score": round(score, 2)})
    out.sort(key=lambda x: -x["score"])
    return out[:12]


def simplify(geom):
    def ring(r):
        pts, last = [], None
        for lon, lat in r[:: max(1, len(r) // 60)]:
            p = (round(lon, 2), round(lat, 2))
            if p != last:
                pts.append(p)
                last = p
        return pts
    if geom["type"] == "Polygon":
        return [ring(geom["coordinates"][0])]
    if geom["type"] == "MultiPolygon":
        return [ring(p[0]) for p in geom["coordinates"]]
    return []


def alerts():
    d = json.loads(http("https://api.weather.gov/alerts/active?status=actual&message_type=alert,update",
                        headers={"User-Agent": "trends-now weather widget (github.com/cardboardclub)", "Accept": "application/geo+json"}))
    picked = []
    for f in d["features"]:
        p = f["properties"]
        if p["event"] not in KEY_ALERTS:
            continue
        picked.append({"event": p["event"], "sev": p.get("severity"), "area": p.get("areaDesc", "")[:160],
                       "ends": p.get("ends") or p.get("expires"), "geo": simplify(f["geometry"]) if f.get("geometry") else [],
                       "zones": [z.rsplit("/", 1)[-1] for z in p.get("affectedZones", [])][:30]})
    # zone-based alerts (most winter/flood products) carry no polygon: borrow the zone outlines, capped per run
    zones = sorted({z for a in picked if not a["geo"] for z in a["zones"]})[:150]

    def zone(z):
        kind = "county" if z[2] == "C" else "forecast"
        try:
            g = json.loads(http(f"https://api.weather.gov/zones/{kind}/{z}",
                                headers={"User-Agent": "trends-now weather widget (github.com/cardboardclub)"}, tries=2))
            return z, simplify(g["geometry"]) if g.get("geometry") else []
        except Exception:
            return z, []
    with ThreadPoolExecutor(8) as ex:
        zg = dict(ex.map(zone, zones))
    for a in picked:
        if not a["geo"]:
            a["geo"] = [r for z in a["zones"] for r in zg.get(z, [])]
        a.pop("zones")
    rank = {e: i for i, e in enumerate(KEY_ALERTS)}
    picked.sort(key=lambda a: rank[a["event"]])
    return picked


def main(out_path):
    try:
        prev = json.loads(http(PUBLISHED + f"?_={int(time.time())}"))
    except Exception:
        prev = {}
    data = {"updated": int(time.time())}
    fc = prev.get("forecast")
    if not fc or time.time() - fc.get("fetched", 0) > FORECAST_MAX_AGE:
        try:
            fc = forecast()
            print(f"forecast: {len(fc['times'])} steps x {len(fc['rain'][0])} cells")
        except Exception as exc:
            print("forecast failed:", exc)
    else:
        print("forecast: reusing copy from", datetime.fromtimestamp(fc["fetched"], PT))
    if fc:
        data["forecast"] = fc
        data["storms"] = storms(fc)
        print("storms:", [(s["where"], s["kinds"]) for s in data["storms"][:6]])
    try:
        data["alerts"] = alerts()
        print("alerts:", len(data["alerts"]), "with shapes:", sum(1 for a in data["alerts"] if a["geo"]))
    except Exception as exc:
        print("alerts failed:", exc)
        data["alerts"] = prev.get("alerts", [])
    json.dump(data, open(out_path, "w"), separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site/weather.json")
