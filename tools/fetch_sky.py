#!/usr/bin/env python3
"""Build one small data file per sky page: data/sky/<town>.json.

Usage: python3 tools/fetch_sky.py [--town ramsgate] [--force-daily] [--out-dir data/sky] [--now 2026-12-04T17:05Z]

Run by .github/workflows/sky-data.yml, which the Cloudflare timer (tools/timer/) starts at 12:05 and then
hourly 17:05-08:05 Europe/London. Each town file has four parts, each with its own "at" time, and a part
that cannot be refreshed keeps its previous copy (the same fail-soft rule as fetch_kp.py and fetch_orbit.py):

- daily   computed here, no network: tonight's twilight bands, dark window (astronomical night with the
          Moon down), Moon card, planets, meteor showers, ISS passes. Rebuilt once per night: the "night"
          is the London date of the evening, rolling over at 12:00 London time.
- weather Open-Meteo hourly: cloud by layer, visibility, temperature, dew point, rain chance, wind, plus
          fog and dew flags worked out here. Every run.
- seeing  7Timer! ASTRO 3-hourly seeing and transparency (coarse, so the page labels it "indicative").
          Refetched when over 3 hours old.
- space   copied from data/kp.json (AuroraWatch UK status, Kp forecast), which the ISS job keeps fresh.

Times in the file are UTC ("...Z"); the page shows them in Europe/London time.
Inputs: tools/sky_static.json (towns and the yearly meteor list), data/orbit.json (ISS and Tiangong orbits), data/kp.json.
Needs skyfield and skyfield-data (DE421 ephemeris, bundled) and sgp4 (for the ISS passes).

Logs carry only town names, part names, counts and error types. The whole file is checked with
log_guard.scan() before it is written, and the workflow runs this script through tools/log_guard.py.
"""
import argparse, datetime as dt, importlib.util, json, math, os, sys, urllib.parse, urllib.request, warnings
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LONDON = ZoneInfo("Europe/London")
UTC = dt.timezone.utc
ISO = "%Y-%m-%dT%H:%MZ"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
SEVEN_TIMER = "https://www.7timer.info/bin/astro.php"
OM_VARS = ["cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "visibility", "temperature_2m",
           "dew_point_2m", "precipitation_probability", "wind_speed_10m"]
SEEING_HOURS = 3        # refetch 7Timer! when its part is older than this
STALE_HOURS = {"weather": 3, "seeing": 12, "space": 2}
PLANETS = [("Mercury", "mercury"), ("Venus", "venus"), ("Mars", "mars"), ("Jupiter", "jupiter barycenter"),
           ("Saturn", "saturn barycenter"), ("Uranus", "uranus barycenter"), ("Neptune", "neptune barycenter")]
COMPASS = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split()
LEVELS = {0: "night", 1: "astronomical", 2: "nautical", 3: "civil", 4: "day"}
USER_AGENT = "Baskers1-dashboards sky pages (GitHub Actions)"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tools", name + ".py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


log_guard = _load("log_guard")


# ---------- small helpers ----------

def iso(t):
    """A Skyfield Time or an aware datetime as 'YYYY-MM-DDTHH:MMZ' (rounded to the nearest minute)."""
    d = t.utc_datetime() if hasattr(t, "utc_datetime") else t.astimezone(UTC)
    d = (d + dt.timedelta(seconds=30)).replace(second=0, microsecond=0)
    return d.strftime(ISO)


def parse_iso(s):
    return dt.datetime.strptime(s, ISO).replace(tzinfo=UTC)


def compass(az):
    return COMPASS[int((az + 11.25) % 360 // 22.5)]


def night_of(now):
    """The London date of the evening a night belongs to; it rolls over at 12:00 London time."""
    local = now.astimezone(LONDON)
    return (local - dt.timedelta(hours=12)).date()


def window(night):
    """Noon to noon in London time, as aware datetimes (a clock change in between is handled)."""
    t0 = dt.datetime(night.year, night.month, night.day, 12, tzinfo=LONDON)
    nxt = night + dt.timedelta(days=1)
    return t0, dt.datetime(nxt.year, nxt.month, nxt.day, 12, tzinfo=LONDON)


def hours_old(at, now):
    for fmt in (ISO, "%Y-%m-%dT%H:%M:%SZ"):  # data/kp.json writes seconds, this file does not
        try:
            return (now - dt.datetime.strptime(at, fmt).replace(tzinfo=UTC)).total_seconds() / 3600
        except (TypeError, ValueError):
            pass
    return 1e9


def subtract(spans, holes):
    """Parts of spans [(a, b)] not covered by holes [(a, b)]; all values comparable (datetimes)."""
    out = []
    for a, b in spans:
        cur = [(a, b)]
        for h0, h1 in holes:
            nxt = []
            for x0, x1 in cur:
                if h1 <= x0 or h0 >= x1:
                    nxt.append((x0, x1))
                    continue
                if h0 > x0:
                    nxt.append((x0, h0))
                if h1 < x1:
                    nxt.append((h1, x1))
            cur = nxt
        out += cur
    return [(a, b) for a, b in out if b > a]


# ---------- daily part: computed with Skyfield ----------

def skyfield_setup():
    with warnings.catch_warnings():
        # skyfield-data warns that its bundled Earth-rotation table has expired. That table only
        # matters for sub-second accuracy; builtin=True uses Skyfield's own tables, checked to the
        # minute against USNO (tools/test_fetch_sky.py).
        warnings.simplefilter("ignore", RuntimeWarning)
        from skyfield.api import Loader
        from skyfield_data import get_skyfield_data_path
        load = Loader(get_skyfield_data_path(), verbose=False)
        return load.timescale(builtin=True), load("de421.bsp")


def up_spans(obs, body, T0, T1, up_at_start, ts):
    """[(rise, set)] datetimes within the window, from find_risings/find_settings (top limb, refraction)."""
    from skyfield import almanac
    rt, ry = almanac.find_risings(obs, body, T0, T1)
    st, sy = almanac.find_settings(obs, body, T0, T1)
    ev = sorted([(t.utc_datetime(), "rise") for t, y in zip(rt, ry) if y] +
                [(t.utc_datetime(), "set") for t, y in zip(st, sy) if y])
    spans, start = [], T0.utc_datetime() if up_at_start else None
    for t, kind in ev:
        if kind == "rise" and start is None:
            start = t
        elif kind == "set" and start is not None:
            spans.append((start, t)); start = None
    if start is not None:
        spans.append((start, T1.utc_datetime()))
    rises = [t for t, k in ev if k == "rise"]
    sets = [t for t, k in ev if k == "set"]
    return spans, rises, sets


def altaz(obs, body, T):
    alt, az, _ = obs.at(T).observe(body).apparent().altaz()
    return alt.degrees, az.degrees


def compute_daily(lat, lon, night, ts, eph, showers, now):
    from skyfield import almanac
    from skyfield.api import Star, wgs84
    from skyfield.magnitudelib import planetary_magnitude
    import numpy as np

    w0, w1 = window(night)
    T0, T1 = ts.from_datetime(w0), ts.from_datetime(w1)
    topos = wgs84.latlon(lat, lon)
    earth, sun, moon = eph["earth"], eph["sun"], eph["moon"]
    obs = earth + topos

    # twilight bands, noon to noon
    f = almanac.dark_twilight_day(eph, topos)
    times, levels = almanac.find_discrete(T0, T1, f)
    edges = [w0.astimezone(UTC)] + [t.utc_datetime() for t in times] + [w1.astimezone(UTC)]
    lv = [int(f(T0))] + [int(x) for x in levels]
    bands = [(edges[i], edges[i + 1], lv[i]) for i in range(len(lv)) if edges[i + 1] > edges[i]]
    twilight = [{"from": iso(a), "to": iso(b), "level": LEVELS[l]} for a, b, l in bands if l < 4]

    sun_spans, sun_rises, sun_sets = up_spans(obs, sun, T0, T1, True, ts)
    sunset = sun_sets[0] if sun_sets else None
    sunrise = next((t for t in sun_rises if sunset is None or t > sunset), None)

    darkest = min(lv)
    dark_level = 0 if darkest == 0 else darkest  # in a UK summer there may be no astronomical night
    dark_spans = [(a, b) for a, b, l in bands if l == dark_level] if darkest < 4 else []

    moon_up0 = altaz(obs, moon, T0)[0] > -0.833
    moon_spans, moon_rises, moon_sets = up_spans(obs, moon, T0, T1, moon_up0, ts)
    dark = subtract(dark_spans, moon_spans)

    # Moon card, sampled at local midnight
    midnight = dt.datetime(w1.year, w1.month, w1.day, 0, tzinfo=LONDON)
    mid = ts.from_datetime(midnight)
    angle = almanac.moon_phase(eph, mid).degrees
    pt, py = almanac.find_discrete(ts.from_datetime(now), ts.from_datetime(now + dt.timedelta(days=31)),
                                   almanac.moon_phases(eph))
    nxt = {int(y): t for t, y in reversed(list(zip(pt, py)))}  # earliest of each phase wins
    moon_card = {
        "phase": phase_name(angle), "angle": round(angle), "lit": round(100 * almanac.fraction_illuminated(eph, "moon", mid)),
        # the first rise and set after sunset: None means it is already up at sunset / still up at noon
        "rise": first_after(moon_rises, sunset), "set": first_after(moon_sets, sunset),
        "nextNew": iso(nxt[0]) if 0 in nxt else None, "nextFull": iso(nxt[2]) if 2 in nxt else None,
    }
    if 0 in nxt:
        moon_card["daysToNew"] = round((nxt[0].utc_datetime() - now).total_seconds() / 86400, 1)

    # sample the hours with the Sun below -6 degrees (civil dusk to civil dawn) every 10 minutes
    night_spans = [(a, b) for a, b, l in bands if l <= 2]
    samples = []
    for a, b in night_spans:
        n = max(2, int((b - a).total_seconds() // 600) + 1)
        samples += [a + (b - a) * i / (n - 1) for i in range(n)]
    planets = []
    if samples:
        T = ts.from_datetimes(samples)
        for name, key in PLANETS:
            alt, az = altaz(obs, eph[key], T)
            i = int(np.argmax(alt))
            if alt[i] < 5:
                continue
            spans, rises, sets = up_spans(obs, eph[key], T0, T1, altaz(obs, eph[key], T0)[0] > -0.567, ts)
            tb = T[i]
            planets.append({
                "name": name, "best": iso(samples[i]), "alt": round(float(alt[i])), "dir": compass(float(az[i])),
                "mag": round(float(planetary_magnitude(earth.at(tb).observe(eph[key]))), 1),
                "rise": first_after(rises, sunset), "set": first_after(sets, sunset),
                "upAllNight": not rises and not sets and bool(spans),
            })
        planets.sort(key=lambda p: p["mag"])

    # meteor showers active tonight or starting within 14 days
    meteors = []
    look = dark_spans or night_spans
    for s in showers:
        a, b = dt.date.fromisoformat(s["from"]), dt.date.fromisoformat(s["to"])
        if not (a <= night + dt.timedelta(days=14) and b >= night):
            continue
        peak = parse_iso(s["peak"])
        ralt = None
        if look:
            pts = [x for p0, p1 in look for x in (p0 + (p1 - p0) * k / 12 for k in range(13))]
            ralt = round(float(np.max(altaz(obs, Star(ra_hours=s["ra"] / 15, dec_degrees=s["dec"]), ts.from_datetimes(pts))[0])))
        meteors.append({
            "name": s["name"], "code": s["code"], "zhr": s["zhr"], "from": s["from"], "to": s["to"],
            "peak": s["peak"], "peakApprox": s["peakApprox"], "active": a <= night + dt.timedelta(days=1) and b >= night,
            "daysToPeak": round((peak - midnight).total_seconds() / 86400, 1),
            "radiantMaxAlt": ralt,
            "moonLitAtPeak": round(100 * almanac.fraction_illuminated(eph, "moon", ts.from_datetime(peak))),
        })
    meteors.sort(key=lambda m: m["peak"])

    return {
        "night": night.isoformat(),
        "sunset": iso(sunset) if sunset else None, "sunrise": iso(sunrise) if sunrise else None,
        "twilight": twilight,
        "darkLevel": LEVELS[dark_level] if darkest < 4 else None,
        "dark": [[iso(a), iso(b)] for a, b in dark],
        "darkMin": round(sum((b - a).total_seconds() for a, b in dark) / 60),
        "moonUp": [[iso(a), iso(b)] for a, b in moon_spans],
        "moon": moon_card,
        "planets": planets,
        "meteors": meteors,
    }


def first_after(events, t):
    later = [e for e in events if t is None or e >= t]
    return iso(later[0]) if later else None


def phase_name(a):
    for lim, n in [(10, "New Moon"), (80, "Waxing Crescent"), (100, "First Quarter"), (170, "Waxing Gibbous"),
                   (190, "Full Moon"), (260, "Waning Gibbous"), (280, "Last Quarter"), (350, "Waning Crescent")]:
        if a < lim:
            return n
    return "New Moon"


def iss_passes(orbit, towns, now):
    """{town: [pass, ...]} for 10 days, with the same rules as the Space Weather page (fetch_orbit.passes)."""
    fo = _load("fetch_orbit")
    sts = fo.states(orbit["tle"], now.replace(second=0, microsecond=0), fo.DAYS * 1440, 20)
    return {k: fo.passes(sts, lat, lon) for k, (lat, lon) in towns.items()}


def tiangong_passes(orbit, towns, now):
    """{town: {"passes": [...], "maxEl": degrees}} for 10 days, same rules as the ISS. Tiangong's orbit is tilted
    41.5 degrees, so from Britain it only ever skims the southern sky; maxEl says how high it can ever get from
    each town, so a town where it never reaches 10 degrees can say so instead of "no passes"."""
    fo = _load("fetch_orbit")
    tle = orbit["tleTiangong"]
    sts = fo.states(tle, now.replace(second=0, microsecond=0), fo.DAYS * 1440, 20)
    return {k: {"passes": fo.passes(sts, lat, lon, std_mag=fo.TIANGONG_MAG), "maxEl": fo.max_elevation(lat, tle)}
            for k, (lat, lon) in towns.items()}


# ---------- network parts ----------

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def parse_open_meteo(text, night):
    """Columns for the noon-to-noon window. Open-Meteo is asked for GMT, so its times are UTC."""
    h = json.loads(text)["hourly"]
    w0, w1 = (x.astimezone(UTC) for x in window(night))
    t = [dt.datetime.strptime(s, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC) for s in h["time"]]
    keep = [i for i, x in enumerate(t) if w0 <= x < w1]
    if len(keep) < 12:
        raise ValueError(f"only {len(keep)} forecast hours in tonight's window")
    col = lambda k: [h[k][i] for i in keep]
    vis = [None if v is None else round(v / 1000, 1) for v in col("visibility")]
    temp, dew = col("temperature_2m"), col("dew_point_2m")
    return {
        "t": [t[i].strftime(ISO) for i in keep],
        "low": col("cloud_cover_low"), "mid": col("cloud_cover_mid"), "high": col("cloud_cover_high"),
        "total": col("cloud_cover"), "visKm": vis, "temp": temp, "dew": dew,
        "rain": col("precipitation_probability"), "wind": col("wind_speed_10m"),
        # fog: visibility under 1 km. dew: air within 2 degrees C of its dew point, so optics mist up.
        "fog": [int(v is not None and v < 1) for v in vis],
        "dewRisk": [int(a is not None and b is not None and a - b <= 2) for a, b in zip(temp, dew)],
    }


def parse_7timer(text, night):
    d = json.loads(text)
    init = dt.datetime.strptime(d["init"], "%Y%m%d%H").replace(tzinfo=UTC)
    w0, w1 = (x.astimezone(UTC) for x in window(night))
    out = {"init": init.strftime(ISO), "t": [], "cloud": [], "seeing": [], "transp": []}
    for r in d["dataseries"]:
        t = init + dt.timedelta(hours=int(r["timepoint"]))
        if w0 <= t < w1:
            out["t"].append(t.strftime(ISO))
            # 7Timer! scales: cloud 1-9, seeing 1-8 and transparency 1-8; 1 is best. -9999 means missing.
            for k, src in (("cloud", "cloudcover"), ("seeing", "seeing"), ("transp", "transparency")):
                v = r.get(src)
                out[k].append(v if isinstance(v, int) and 1 <= v <= 9 else None)
    if not out["t"]:
        raise ValueError("no 7Timer! rows in tonight's window")
    return out


def g_scale(kp):
    k = round(kp)
    return f"G{min(k - 4, 5)}" if k >= 5 else None


def space_part(kp, now):
    if not kp:
        raise ValueError("data/kp.json missing")
    fc = [r for r in kp.get("forecast", []) if parse_iso(r["t"]) >= now - dt.timedelta(hours=3)][:24]
    g = [g_scale(r["kp"]) for r in fc if r["kind"] == "predicted"]
    g = [x for x in g if x]
    return {"at": kp.get("forecastAt") or kp.get("fetchedAt"), "aurorawatch": (kp.get("aurorawatch") or {}).get("status"),
            "aurorawatchAt": kp.get("aurorawatchAt"), "kp": fc, "gMax": max(g) if g else None}


# ---------- one town ----------

def build_town(town, lat, lon, now, old, static, ctx, fetch=get, force_daily=False):
    night = night_of(now)
    snap = {"town": town, "lat": lat, "lon": lon, "generated": iso(now), "night": night.isoformat()}
    errors, notes = [], []

    # daily (no network)
    if not force_daily and (old.get("daily") or {}).get("night") == night.isoformat() and "dailyAt" in old:
        snap["daily"], snap["dailyAt"] = old["daily"], old["dailyAt"]
        notes.append("daily kept")
    else:
        try:
            d = compute_daily(lat, lon, night, ctx["ts"], ctx["eph"], static["showers"], now)
            d["iss"] = (ctx.get("iss") or {}).get(town, [])
            d["issTleAt"] = ctx.get("issTleAt")
            tg = (ctx.get("tiangong") or {}).get(town)
            if tg is not None:
                d["tiangong"], d["tiangongMaxEl"], d["tiangongTleAt"] = tg["passes"], tg["maxEl"], ctx.get("tiangongTleAt")
            snap["daily"], snap["dailyAt"] = d, iso(now)
            notes.append(f"daily {night} new: {len(d['planets'])} planets, {len(d['iss'])} ISS passes")
        except Exception as e:
            errors.append({"source": "daily", "error": type(e).__name__})
            if "daily" in old:
                snap["daily"], snap["dailyAt"] = old["daily"], old.get("dailyAt")

    # weather (every run)
    q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "hourly": ",".join(OM_VARS),
                                "timezone": "GMT", "forecast_days": 3, "wind_speed_unit": "kmh"})
    try:
        snap["weather"], snap["weatherAt"] = parse_open_meteo(fetch(f"{OPEN_METEO}?{q}"), night), iso(now)
        notes.append("open-meteo ok")
    except Exception as e:
        errors.append({"source": "weather", "error": type(e).__name__})
        if "weather" in old:
            snap["weather"], snap["weatherAt"] = old["weather"], old.get("weatherAt")

    # seeing (7Timer!, at most every SEEING_HOURS, and always when the night has changed)
    oldsee = old.get("seeing")
    if oldsee and hours_old(old.get("seeingAt"), now) < SEEING_HOURS and old.get("night") == night.isoformat():
        snap["seeing"], snap["seeingAt"] = oldsee, old["seeingAt"]
    else:
        q = urllib.parse.urlencode({"lon": lon, "lat": lat, "ac": 0, "unit": "metric", "output": "json", "tzshift": 0})
        try:
            try:
                text = fetch(f"{SEVEN_TIMER}?{q}")
            except Exception:  # 7Timer!'s https has been unreliable in the past; its plain http is the same data
                text = fetch(f"{SEVEN_TIMER.replace('https:', 'http:')}?{q}")
            snap["seeing"], snap["seeingAt"] = parse_7timer(text, night), iso(now)
            notes.append("7timer ok")
        except Exception as e:
            errors.append({"source": "seeing", "error": type(e).__name__})
            if oldsee:
                snap["seeing"], snap["seeingAt"] = oldsee, old.get("seeingAt")

    # space weather (copied from data/kp.json)
    try:
        sp = space_part(ctx.get("kp"), now)
        snap["space"], snap["spaceAt"] = sp, sp["at"]
    except Exception as e:
        errors.append({"source": "space", "error": type(e).__name__})
        if "space" in old:
            snap["space"], snap["spaceAt"] = old["space"], old.get("spaceAt")

    stale = []
    if (snap.get("daily") or {}).get("night") != night.isoformat():
        stale.append("daily")
    for part, hrs in STALE_HOURS.items():
        if hours_old(snap.get(part + "At"), now) > hrs:
            stale.append(part)
    snap["stale"], snap["errors"] = stale, errors
    snap["warnings"] = meteor_list_warning(static["showers"], now)
    return snap, notes


def meteor_list_warning(showers, now):
    last = max(dt.date.fromisoformat(s["to"]) for s in showers)
    if (last - now.date()).days <= 30:
        return [f"meteor list in tools/sky_static.json ends {last.isoformat()}: add next year's IMO calendar"]
    return []


# ---------- main ----------

def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_json(path, obj):
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    hits = log_guard.scan(text)
    if hits:  # never publish anything that looks private
        raise ValueError(f"refusing to write {os.path.basename(path)}: matched {sorted({n for _, n in hits})}")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)  # never leave a half-written file for the page to read


def main(argv, fetch=get):
    ap = argparse.ArgumentParser()
    ap.add_argument("--town", action="append")
    ap.add_argument("--force-daily", action="store_true")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "data", "sky"))
    ap.add_argument("--now")
    a = ap.parse_args(argv[1:])
    now = parse_iso(a.now) if a.now else dt.datetime.now(UTC).replace(second=0, microsecond=0)
    static = read_json(os.path.join(ROOT, "tools", "sky_static.json"))
    towns = {k: v for k, v in static["towns"].items() if not a.town or k in a.town}
    if a.town and len(towns) != len(set(a.town)):
        print("unknown town in", a.town, file=sys.stderr)
        return 2
    os.makedirs(a.out_dir, exist_ok=True)

    ts, eph = skyfield_setup()
    ctx = {"ts": ts, "eph": eph, "kp": read_json(os.path.join(ROOT, "data", "kp.json"))}
    olds = {t: read_json(os.path.join(a.out_dir, t + ".json")) for t in towns}
    night = night_of(now).isoformat()
    if a.force_daily or any((o.get("daily") or {}).get("night") != night for o in olds.values()):
        orbit = read_json(os.path.join(ROOT, "data", "orbit.json"))
        try:
            ctx["iss"], ctx["issTleAt"] = iss_passes(orbit, towns, now), orbit.get("tleAt")
        except Exception as e:
            print(f"::warning::ISS passes not worked out: {type(e).__name__}")
        try:
            ctx["tiangong"], ctx["tiangongTleAt"] = tiangong_passes(orbit, towns, now), orbit.get("tleTiangongAt")
        except Exception as e:
            print(f"::warning::Tiangong passes not worked out: {type(e).__name__}")

    failed_weather = 0
    for town, (lat, lon) in towns.items():
        snap, notes = build_town(town, lat, lon, now, olds[town], static, ctx, fetch, a.force_daily)
        write_json(os.path.join(a.out_dir, town + ".json"), snap)
        print(f"{town}: " + ", ".join(notes) + (f" | stale: {snap['stale']}" if snap["stale"] else ""))
        for e in snap["errors"]:
            print(f"::warning::{town} {e['source']} failed: {e['error']}")
        failed_weather += any(e["source"] == "weather" for e in snap["errors"])
        for w in snap["warnings"]:
            print(f"::warning::{w}")
    if failed_weather == len(towns):
        print("::error::Open-Meteo failed for every town")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
