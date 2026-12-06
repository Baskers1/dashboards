"""Self-check for fetch_aurora.py (no network): python3 tools/test_fetch_aurora.py"""
import datetime as dt, importlib.util, json, os, tempfile

spec = importlib.util.spec_from_file_location("f", os.path.join(os.path.dirname(__file__), "fetch_aurora.py"))
f = importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
NOW = dt.datetime(2026, 12, 6, 22, 0, tzinfo=dt.timezone.utc)
TOWNS = {"ramsgate": [51.335, 1.418], "plymouth": [50.371, -4.142], "rickmansworth": [51.639, -0.469],
         "dundee": [56.462, -2.971]}


def noaa(cells, fmt="[Longitude, Latitude, Aurora]", drop=0):
    """A file shaped like NOAA's: every cell of the 1-degree grid, all 0 except `cells`."""
    coords = [[lon, lat, cells.get((lon, lat), 0)] for lon in range(360) for lat in range(-90, 91)]
    return json.dumps({"Observation Time": "2026-12-06T21:10:00Z", "Forecast Time": "2026-12-06T22:15:00Z",
                       "Data Format": fmt, "type": "MultiPoint", "coordinates": coords[drop:]})


# quiet night: every town 0
s = f.build(noaa({}), TOWNS, NOW)
assert s["observed"] == "2026-12-06T21:10Z" and s["forecastFor"] == "2026-12-06T22:15Z" and s["rangeKm"] == 1000
assert all(v == {"overhead": 0, "north": 0} for v in s["towns"].values()), s["towns"]

# Ramsgate: own cell counts as overhead; 59N on its longitude is ~850 km north (in range);
# 61N is ~1,070 km (out of range); a strong cell to the SOUTH never counts
s = f.build(noaa({(1, 51): 5, (1, 59): 40, (1, 61): 90, (1, 49): 80}), {"ramsgate": TOWNS["ramsgate"]}, NOW)
assert s["towns"]["ramsgate"] == {"overhead": 5, "north": 40}, s["towns"]

# west of Greenwich: NOAA's longitudes run 0-359, so -4 is cell 356 and -1 is cell 359
s = f.build(noaa({(356, 50): 7, (359, 56): 33}), TOWNS, NOW)
assert s["towns"]["plymouth"]["overhead"] == 7, s["towns"]["plymouth"]
assert s["towns"]["rickmansworth"] == {"overhead": 0, "north": 33}, s["towns"]["rickmansworth"]
assert s["towns"]["dundee"]["north"] == 33, "a cell 0.5 degrees south of Dundee's latitude rounds to its row"

# Dundee sees further north than Ramsgate: a cell at 64N is ~840 km from Dundee, ~1,410 km from Ramsgate
s = f.build(noaa({(357, 64): 60}), TOWNS, NOW)
assert s["towns"]["dundee"]["north"] == 60 and s["towns"]["ramsgate"]["north"] == 0, s["towns"]

# a changed or broken file is refused, never half-read
for bad in (noaa({}, fmt="[Latitude, Longitude, Aurora]"), noaa({}, drop=1), "not json",
            noaa({(1, 51): 101})):
    try:
        f.parse(bad); raise AssertionError("bad file must be refused")
    except AssertionError:
        raise
    except Exception:
        pass

# main: writes on success; on failure leaves the previous file exactly as it was and exits 1
d = tempfile.mkdtemp(); out = os.path.join(d, "aurora.json")
assert f.main(["x", out], NOW, lambda url: noaa({(1, 59): 12}), TOWNS) == 0
saved = open(out).read()
assert json.loads(saved)["towns"]["ramsgate"]["north"] == 12
def down(url): raise OSError("boom")
assert f.main(["x", out], NOW, down, TOWNS) == 1 and open(out).read() == saved
assert f.main(["x", out], NOW, lambda url: noaa({}, drop=5), TOWNS) == 1 and open(out).read() == saved
assert not os.path.exists(out + ".tmp")

# the real town list loads and every town gets both numbers
real = f.load_towns()
s = f.build(noaa({}), real, NOW)
assert set(s["towns"]) == set(real) and all(set(v) == {"overhead", "north"} for v in s["towns"].values())
print("fetch_aurora ok")
