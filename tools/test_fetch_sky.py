"""Self-check for fetch_sky.py (no network): python3 tools/test_fetch_sky.py

Needs skyfield, skyfield-data and sgp4 (the same as the sky-data workflow).
The astronomy checks use the USNO reference times recorded in the research doc
"Night Sky Dashboard - Art of the Possible" (Ramsgate, 3-4 Dec 2026). The Open-Meteo and 7Timer!
responses below are constructed in each service's documented shape, not copied from a live reply.
"""
import datetime as dt, importlib.util, json, os, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("f", os.path.join(HERE, "fetch_sky.py"))
f = importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
UTC = dt.timezone.utc
STATIC = json.load(open(os.path.join(HERE, "sky_static.json"), encoding="utf-8"))
TS, EPH = f.skyfield_setup()
RAMSGATE = STATIC["towns"]["ramsgate"]


def near(got, want, minutes=1):
    g = f.parse_iso(got)
    w = dt.datetime.strptime(want, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    assert abs((g - w).total_seconds()) <= minutes * 60, (got, want)


# --- night and window rules ---
L = f.LONDON
assert f.night_of(dt.datetime(2026, 12, 4, 11, 59, tzinfo=L)) == dt.date(2026, 12, 3)
assert f.night_of(dt.datetime(2026, 12, 4, 12, 0, tzinfo=L)) == dt.date(2026, 12, 4)
assert f.night_of(dt.datetime(2026, 7, 1, 10, 30, tzinfo=UTC)) == dt.date(2026, 6, 30), "11:30 BST is still last night"
w0, w1 = f.window(dt.date(2026, 3, 28))  # clocks go forward early on 29 Mar 2026
assert (w1.astimezone(UTC) - w0.astimezone(UTC)).total_seconds() == 23 * 3600, (w0, w1)

# --- interval subtraction ---
t = lambda h: dt.datetime(2026, 1, 1, tzinfo=UTC) + dt.timedelta(hours=h)
assert f.subtract([(t(0), t(10))], [(t(2), t(3)), (t(8), t(12))]) == [(t(0), t(2)), (t(3), t(8))]
assert f.subtract([(t(0), t(1))], [(t(-1), t(2))]) == []
assert f.subtract([(t(0), t(1))], []) == [(t(0), t(1))]

# --- astronomy against USNO, Ramsgate, the night of 3 Dec 2026 ---
NOW = dt.datetime(2026, 12, 3, 17, 0, tzinfo=UTC)
d = f.compute_daily(*RAMSGATE, dt.date(2026, 12, 3), TS, EPH, STATIC["showers"], NOW)
near(d["sunset"], "2026-12-03 15:48")
near(d["twilight"][0]["to"], "2026-12-03 16:27")            # end of civil twilight
assert d["twilight"][0]["level"] == "civil"
near(d["sunrise"], "2026-12-04 07:41")
near(d["moon"]["rise"], "2026-12-04 02:50")                  # find_risings: the Moon's top edge
near(d["moon"]["nextNew"], "2026-12-09 00:52")
assert d["darkLevel"] == "night" and d["darkMin"] > 0
# the dark window ends when the Moon rises
assert d["dark"][-1][1] == d["moon"]["rise"], (d["dark"], d["moon"]["rise"])
assert any(m["code"] == "GEM" and m["active"] for m in d["meteors"]), "Geminids are active from 4 Dec"
assert not any(m["code"] == "PER" for m in d["meteors"])
assert d["planets"] and all(p["alt"] >= 5 for p in d["planets"])
assert [p["mag"] for p in d["planets"]] == sorted(p["mag"] for p in d["planets"]), "brightest first"
for p in d["planets"]:  # rise/set shown only if after sunset
    for k in ("rise", "set"):
        assert p[k] is None or p[k] >= d["sunset"], (p, k)

# --- a Scottish midsummer night has no astronomical night, so the darkest band is used ---
s = f.compute_daily(*STATIC["towns"]["dundee"], dt.date(2026, 6, 21), TS, EPH, STATIC["showers"],
                    dt.datetime(2026, 6, 21, 20, 0, tzinfo=UTC))
assert s["darkLevel"] in ("nautical", "astronomical") and not any(b["level"] == "night" for b in s["twilight"]), s["darkLevel"]

# --- Open-Meteo (constructed, documented shape: hourly arrays keyed by variable, GMT times) ---
hours = [dt.datetime(2026, 12, 4, 0, tzinfo=UTC) + dt.timedelta(hours=i) for i in range(72)]
OM = {"hourly": {"time": [h.strftime("%Y-%m-%dT%H:%M") for h in hours]}}
for k in f.OM_VARS:
    OM["hourly"][k] = [10] * 72
OM["hourly"]["visibility"] = [24000.0] * 72
OM["hourly"]["visibility"][20] = 800.0          # 20:00: fog
OM["hourly"]["temperature_2m"] = [5.0] * 72
OM["hourly"]["dew_point_2m"] = [1.0] * 72
OM["hourly"]["dew_point_2m"][22] = 3.5          # 22:00: within 2 degrees, dew risk
w = f.parse_open_meteo(json.dumps(OM), dt.date(2026, 12, 4))
assert w["t"][0] == "2026-12-04T12:00Z" and w["t"][-1] == "2026-12-05T11:00Z" and len(w["t"]) == 24
assert w["fog"][8] == 1 and sum(w["fog"]) == 1 and w["visKm"][8] == 0.8
assert w["dewRisk"][10] == 1 and sum(w["dewRisk"]) == 1
try:
    f.parse_open_meteo(json.dumps({"hourly": {"time": []}}), dt.date(2026, 12, 4)); raise AssertionError
except ValueError:
    pass

# --- 7Timer! ASTRO (constructed, documented shape: init YYYYMMDDHH plus 3-hourly timepoints) ---
SEVEN = {"product": "astro", "init": "2026120412", "dataseries": [
    {"timepoint": tp, "cloudcover": 2, "seeing": 3, "transparency": 4, "lifted_index": 10, "rh2m": 5,
     "wind10m": {"direction": "W", "speed": 2}, "temp2m": 5, "prec_type": "none"} for tp in range(3, 73, 3)]}
SEVEN["dataseries"][1]["seeing"] = -9999
sv = f.parse_7timer(json.dumps(SEVEN), dt.date(2026, 12, 4))
assert sv["t"][0] == "2026-12-04T15:00Z" and sv["seeing"][1] is None and sv["transp"][0] == 4
assert all(f.parse_iso(x) < dt.datetime(2026, 12, 5, 12, tzinfo=UTC) for x in sv["t"])

# --- G-scale from Kp ---
assert [f.g_scale(k) for k in (4.33, 4.67, 5.0, 6.0, 9.0)] == [None, "G1", "G1", "G2", "G5"]

# --- one town end to end: fail-soft parts, kept daily, stale flags ---
KP = {"fetchedAt": "2026-12-04T17:00:00Z", "forecastAt": "2026-12-04T17:00:00Z", "aurorawatch": {"status": "yellow"},
      "aurorawatchAt": "2026-12-04T17:00:00Z", "forecast": [
          {"t": "2026-12-04T18:00Z", "kp": 2.0, "kind": "estimated"},
          {"t": "2026-12-05T00:00Z", "kp": 4.67, "kind": "predicted"}]}
ctx = {"ts": TS, "eph": EPH, "kp": KP, "iss": {"ramsgate": []}}
T1 = dt.datetime(2026, 12, 4, 17, 5, tzinfo=UTC)
ok = lambda u: json.dumps(OM) if u.startswith(f.OPEN_METEO) else json.dumps(SEVEN)
snap, notes = f.build_town("ramsgate", *RAMSGATE, T1, {}, STATIC, ctx, ok)
assert snap["errors"] == [] and snap["stale"] == [], snap
assert snap["space"]["aurorawatch"] == "yellow" and snap["space"]["gMax"] == "G1"
assert snap["daily"]["night"] == "2026-12-04"

calls = []
def down(u):
    calls.append(u); raise OSError("offline")
T2 = T1 + dt.timedelta(hours=4)
snap2, _ = f.build_town("ramsgate", *RAMSGATE, T2, snap, STATIC, ctx, down)
assert snap2["daily"] is snap["daily"] and snap2["dailyAt"] == snap["dailyAt"], "same night: daily kept"
assert snap2["weather"] == snap["weather"] and snap2["weatherAt"] == snap["weatherAt"], "failed weather keeps old copy"
assert {e["source"] for e in snap2["errors"]} == {"weather", "seeing"}
assert "weather" in snap2["stale"] and "seeing" not in snap2["stale"], snap2["stale"]
assert any(u.startswith("http://") for u in calls), "7Timer! falls back to plain http"
assert all("offline" not in json.dumps(e) for e in snap2["errors"]), "errors carry only the type"

snap3, _ = f.build_town("ramsgate", *RAMSGATE, T1 + dt.timedelta(hours=1), snap, STATIC, ctx, ok)
assert snap3["seeing"] is snap["seeing"], "7Timer! is not refetched within 3 hours"

T4 = dt.datetime(2026, 12, 5, 12, 5, tzinfo=UTC)
snap4, _ = f.build_town("ramsgate", *RAMSGATE, T4, snap, STATIC, ctx, down)
assert "daily" in snap4["stale"] or snap4["daily"]["night"] == "2026-12-05"
assert snap4["daily"]["night"] == "2026-12-05", "a new night is computed even when the network is down"

# --- the file writer refuses anything that looks private ---
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "x.json")
    f.write_json(p, snap)
    assert json.load(open(p)) == json.loads(json.dumps(snap))
    try:
        f.write_json(os.path.join(tmp, "y.json"), {"note": "mail example.person@example.org"}); raise AssertionError
    except ValueError as e:
        assert "example.org" not in str(e)
    assert not os.path.exists(os.path.join(tmp, "y.json"))

# --- the yearly list ---
assert len(STATIC["towns"]) == 10
for sh in STATIC["showers"]:
    assert sh["from"] <= sh["peak"][:10] <= sh["to"], sh["code"]
    f.parse_iso(sh["peak"])
assert f.meteor_list_warning(STATIC["showers"], dt.datetime(2027, 12, 4, tzinfo=UTC))
assert not f.meteor_list_warning(STATIC["showers"], dt.datetime(2026, 12, 4, tzinfo=UTC))
# both IMO years present, each with the same 13 showers, and no gap at the turn of the year
for yr in ("2026", "2027"):
    assert sorted(x["code"] for x in STATIC["showers"] if x["peak"][:4] == yr) == sorted(
        ["QUA", "LYR", "ETA", "SDA", "CAP", "PER", "DRA", "ORI", "STA", "NTA", "LEO", "GEM", "URS"]), yr
assert any(x["code"] == "QUA" and x["from"] == "2026-12-28" for x in STATIC["showers"])

# Tiangong: per town, passes plus the highest it can ever get; Dundee and Leeds never reach 10 degrees
TG = ["1 48274U 21035A   26338.47237517  .00018028  00000+0  22006-3 0  9995",
      "2 48274  41.4713   7.1143 0008463 352.6746   7.3967 15.59992401319760"]
tgp = f.tiangong_passes({"tleTiangong": TG}, STATIC["towns"], dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC))  # window to 20 Dec: Ramsgate from 18 Dec
assert set(tgp) == set(STATIC["towns"])
assert tgp["dundee"]["maxEl"] < 10 and tgp["leeds"]["maxEl"] < 10 and not tgp["dundee"]["passes"]
assert 13 < tgp["ramsgate"]["maxEl"] < 15.5 and tgp["ramsgate"]["passes"] and tgp["plymouth"]["passes"]
assert all(p["peakEl"] <= tgp[k]["maxEl"] + 0.5 for k in tgp for p in tgp[k]["passes"])
try:
    f.tiangong_passes({}, STATIC["towns"], dt.datetime(2026, 12, 8, tzinfo=UTC)); raise AssertionError("no TLE must raise")
except KeyError:
    pass

print("fetch_sky: all checks passed")
