#!/usr/bin/env python3
"""Light pollution for each sky town, from lightpollutionmap.info. Saves data/sky/lightpollution.json.

Usage: LPM_API_KEY=... python3 tools/fetch_lightpollution.py [out_path]   (default data/sky/lightpollution.json)
Run by hand from .github/workflows/lightpollution.yml (the key is the repository secret LPM_API_KEY).
The source is a fixed atlas, so once a year at most is plenty: about 10 requests a run (free tier: 1,000 a day).

Source: lightpollutionmap.info QueryRaster API, layer wa_2015 = The World Atlas of Artificial Night Sky
Brightness (Falchi et al., Science Advances, 2016). A point query returns the ARTIFICIAL zenith sky
brightness at that spot in mcd/m2. Terms: "the data is free to use"; credit "Jurij Stare,
www.lightpollutionmap.info". Key granted by Jurij Stare on 4 Dec 2026 for this use (cached, credited,
key kept secret).

For each town this saves:
- artificial  mcd/m2, as the atlas gives it
- ratio       artificial / natural sky (the atlas's own measure; natural = 0.171168 mcd/m2 = 22.0 mag/arcsec2)
- sqm         total sky brightness (natural + artificial) in mag/arcsec2, the unit of an SQM meter;
              bigger is darker. mag = -2.5 * log10(total_mcd / 1.08e8)
- bortle      approximate Bortle class from sqm (BORTLE below). The Bortle scale is visual, so this is an
              estimate; the page must say so.

Safety: the key is read from the environment, never written to a file, and never printed: no URL is
printed, and any message is passed through hide() first. Run it under tools/log_guard.py.
All towns or nothing: if any town fails, the previous file is left exactly as it was and it exits 1.
"""
import datetime as dt, json, math, os, sys, time, urllib.parse, urllib.request

API = "https://www.lightpollutionmap.info/api/queryraster"
LAYER = "wa_2015"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATURAL = 0.171168  # mcd/m2, Falchi et al. 2016 (22.0 mag/arcsec2)
# lower sqm bound for each class (darker than or equal to); below the last bound is 8-9
BORTLE = [(21.99, "1"), (21.89, "2"), (21.69, "3"), (20.49, "4"), (19.50, "5"), (18.94, "6"), (18.38, "7")]
CREDIT = "Jurij Stare, www.lightpollutionmap.info"
ATLAS = "Falchi et al. (2016), The new world atlas of artificial night sky brightness"


def hide(text, key):
    return text.replace(key, "***") if key else text


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Baskers1-dashboards (GitHub Actions)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def parse(text):
    """The API answers a point query with one number; errors come back as plain text with HTTP 200."""
    v = float(text.strip())  # raises on any error text
    if not math.isfinite(v) or v < 0 or v > 100:
        raise ValueError("value out of range")
    return v


def sqm(artificial):
    return -2.5 * math.log10((artificial + NATURAL) / 1.08e8)


def bortle(m):
    for bound, cls in BORTLE:
        if m >= bound:
            return cls
    return "8-9"


def town_part(artificial):
    m = sqm(artificial)
    return {"artificial": round(artificial, 4), "ratio": round(artificial / NATURAL, 2),
            "sqm": round(m, 2), "bortle": bortle(m)}


def query(lat, lon, key, fetch):
    q = urllib.parse.urlencode({"ql": LAYER, "qt": "point", "qd": f"{lon},{lat}", "key": key})
    return parse(fetch(f"{API}?{q}"))  # qd is longitude first


def build(towns, key, now, fetch=get, pause=1.0):
    out = {}
    for i, (t, (lat, lon)) in enumerate(towns.items()):
        if i and pause:
            time.sleep(pause)
        out[t] = town_part(query(lat, lon, key, fetch))
    return {"fetchedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "layer": LAYER, "unit": "mcd/m2",
            "natural": NATURAL, "credit": CREDIT, "atlas": ATLAS,
            "link": "https://www.lightpollutionmap.info", "towns": out}


def load_towns():
    with open(os.path.join(ROOT, "tools", "sky_static.json"), encoding="utf-8") as f:
        return json.load(f)["towns"]


def main(argv, now=None, fetch=get, towns=None, key=None, pause=1.0):
    out = argv[1] if len(argv) > 1 else os.path.join(ROOT, "data", "sky", "lightpollution.json")
    key = key if key is not None else os.environ.get("LPM_API_KEY", "")
    if not key:
        print("lightpollution: not saved (LPM_API_KEY is not set)", file=sys.stderr)
        return 1
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        snap = build(towns or load_towns(), key, now, fetch, pause)
    except Exception as e:  # leave the previous file untouched
        print(hide(f"lightpollution: not saved ({type(e).__name__}: {str(e)[:120]})", key), file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, separators=(",", ":"))
    os.replace(tmp, out)
    for t, v in snap["towns"].items():
        print(f"{t}: {v['sqm']} mag/arcsec2, Bortle {v['bortle']}, {v['ratio']}x natural")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
