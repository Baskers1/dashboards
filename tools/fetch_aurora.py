#!/usr/bin/env python3
"""Aurora chance for each sky town, from NOAA SWPC's OVATION aurora forecast. Saves data/aurora.json.

Usage: python3 tools/fetch_aurora.py [out_path]     (default data/aurora.json)
Run by .github/workflows/iss.yml (every 10 minutes, started by the Cloudflare timer).

Source (free, no key): NOAA SWPC ovation_aurora_latest.json, about 0.9 MB. It is a one-degree grid of the
whole Earth, each cell [longitude 0-359, latitude -90..90, chance %], for a time 30 to 90 minutes ahead
(the time the solar wind takes from the L1 monitor to Earth). NOAA issues a new one every few minutes.

What the chance means: the chance of aurora DIRECTLY OVERHEAD that cell. From the UK the aurora is usually
seen low on the northern horizon, from well south of the cells that have any chance, so each town gets two
numbers:
- overhead: the town's own cell
- north:    the highest chance in any cell due north-ish of the town (same latitude or further north) within
            RANGE_KM. NOAA says a bright aurora can be seen from as much as 1,000 km away.
These are a nowcast for the next hour or so, not a forecast for tonight (data/kp.json has the 3-day Kp).

Only the small per-town result is published; the 0.9 MB grid never reaches phones.
On any failure the previous data/aurora.json is left exactly as it was (the page reads forecastFor to
decide whether it is too old to show), and the script exits non-zero.
"""
import datetime as dt, json, math, os, sys, urllib.request

URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RANGE_KM = 1000
EARTH_KM = 6371.0
CELLS = 360 * 181


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Baskers1-dashboards (GitHub Actions)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def iso_z(text):
    """'2026-12-06T09:29:00Z' -> the same, checked; anything else raises."""
    t = dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return t.strftime("%Y-%m-%dT%H:%MZ")


def parse(text):
    """Check NOAA's file and return (observed, forecastFor, grid) where grid[(lon, lat)] = chance."""
    d = json.loads(text)
    if d.get("Data Format") != "[Longitude, Latitude, Aurora]":
        raise ValueError(f"unexpected Data Format {d.get('Data Format')!r}")
    coords = d.get("coordinates") or []
    if len(coords) != CELLS:
        raise ValueError(f"expected {CELLS} cells, got {len(coords)}")
    grid = {}
    for lon, lat, v in coords:
        if not (0 <= lon <= 359 and -90 <= lat <= 90 and 0 <= v <= 100):
            raise ValueError(f"value out of range: {[lon, lat, v]}")
        grid[(int(lon), int(lat))] = int(v)
    return iso_z(d["Observation Time"]), iso_z(d["Forecast Time"]), grid


def km(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    return EARTH_KM * math.acos(max(-1.0, min(1.0, c)))


def town_chance(grid, lat, lon, range_km=RANGE_KM):
    overhead = grid.get((round(lon) % 360, round(lat)), 0)
    north = overhead
    lat_cells = math.ceil(range_km / 111.0)
    lon_cells = math.ceil(range_km / (111.0 * max(0.1, math.cos(math.radians(min(89.0, lat + lat_cells))))))
    for b in range(math.floor(lat), min(90, math.floor(lat) + lat_cells + 1) + 1):
        if b < lat - 0.5:
            continue  # only cells at or north of the town: the UK looks north for aurora
        for a in range(round(lon) - lon_cells, round(lon) + lon_cells + 1):
            if km(lat, lon, b, a) <= range_km:
                north = max(north, grid.get((a % 360, b), 0))
    return {"overhead": overhead, "north": north}


def build(text, towns, now):
    observed, forecast_for, grid = parse(text)
    return {
        "fetchedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "observed": observed,
        "forecastFor": forecast_for,
        "rangeKm": RANGE_KM,
        "source": "NOAA SWPC OVATION aurora forecast",
        "towns": {t: town_chance(grid, lat, lon) for t, (lat, lon) in towns.items()},
    }


def load_towns():
    with open(os.path.join(ROOT, "tools", "sky_static.json"), encoding="utf-8") as f:
        return json.load(f)["towns"]


def main(argv, now=None, fetch=get, towns=None):
    out = argv[1] if len(argv) > 1 else os.path.join(ROOT, "data", "aurora.json")
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        snap = build(fetch(URL), towns or load_towns(), now)
    except Exception as e:  # leave the previous file untouched
        print(f"aurora: not saved ({type(e).__name__}: {str(e)[:200]})", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, separators=(",", ":"))
    os.replace(tmp, out)  # never leave a half-written file for the page to read
    top = max(snap["towns"].items(), key=lambda kv: kv[1]["north"])
    print("saved", out, "| for", snap["forecastFor"], "| highest north:", top[0], top[1]["north"], "%")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
