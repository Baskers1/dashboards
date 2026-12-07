"""Self-check for fetch_lightpollution.py (no network): python3 tools/test_fetch_lightpollution.py"""
import datetime as dt, importlib.util, io, json, os, tempfile, contextlib, urllib.parse

spec = importlib.util.spec_from_file_location("f", os.path.join(os.path.dirname(__file__), "fetch_lightpollution.py"))
f = importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
NOW = dt.datetime(2026, 12, 7, 9, 0, tzinfo=dt.timezone.utc)
KEY = "TESTKEY1234567890"
TOWNS = {"ramsgate": [51.335, 1.418], "dundee": [56.462, -2.971]}

# the natural sky alone is 22.0 mag/arcsec2 and Bortle 1
assert abs(f.sqm(0) - 22.0) < 0.005, f.sqm(0)
assert f.bortle(f.sqm(0)) == "1"
# brighter sky = smaller number; the class boundaries
assert f.sqm(1) < f.sqm(0.1)
assert f.bortle(21.99) == "1" and f.bortle(21.98) == "2" and f.bortle(20.49) == "4" and f.bortle(20.48) == "5"
assert f.bortle(18.38) == "7" and f.bortle(18.37) == "8-9"
p = f.town_part(0.5)
assert p == {"artificial": 0.5, "ratio": 2.92, "sqm": 20.52, "bortle": "4"}, p

# the request: right layer, longitude first, key sent
seen = []
def fake(url):
    seen.append(url); q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["ql"] == ["wa_2015"] and q["qt"] == ["point"] and q["key"] == [KEY]
    lon, lat = map(float, q["qd"][0].split(","))
    return "0.5" if lat < 55 else "0.05"
s = f.build(TOWNS, KEY, NOW, fake, pause=0)
assert "qd=1.418%2C51.335" in seen[0], seen[0]
assert s["towns"]["ramsgate"]["bortle"] == "4" and s["towns"]["dundee"]["sqm"] > s["towns"]["ramsgate"]["sqm"]
assert s["credit"] == "Jurij Stare, www.lightpollutionmap.info" and s["layer"] == "wa_2015"

# API error text (sent with HTTP 200), nonsense numbers: refused
for bad in ("Invalid key", "", "nan", "-1", "1e9"):
    try:
        f.parse(bad); raise AssertionError(f"{bad!r} must be refused")
    except AssertionError:
        raise
    except Exception:
        pass

# main: all or nothing; never prints the key, never writes it to the file
d = tempfile.mkdtemp(); out = os.path.join(d, "lp.json")
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
    assert f.main(["x", out], NOW, fake, TOWNS, KEY, pause=0) == 0
saved = open(out).read()
assert KEY not in saved and KEY not in buf.getvalue()
def leaky(url): raise OSError("failed for " + url)  # an error message that contains the URL and key
def half(url): return "0.5" if "51.335" in url else "Invalid request"
for bad in (leaky, half):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        assert f.main(["x", out], NOW, bad, TOWNS, KEY, pause=0) == 1
    assert open(out).read() == saved, "a failed run must leave the previous file"
    assert KEY not in buf.getvalue(), buf.getvalue()
with contextlib.redirect_stderr(io.StringIO()):
    assert f.main(["x", out], NOW, fake, TOWNS, "", pause=0) == 1  # no key: refuse
assert not os.path.exists(out + ".tmp")

# the real town list loads
assert {"ramsgate", "dundee", "plymouth"} <= set(f.load_towns())
print("fetch_lightpollution ok")
