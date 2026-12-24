"""Self-check for weather_stale.py (no network): python3 tools/test_weather_stale.py"""
import copy, datetime as dt, json, os, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weather_stale as w

NOW = dt.datetime(2026, 12, 24, 15, 56, tzinfo=w.LON)
ms = lambda *a: int(dt.datetime(*a, tzinfo=w.LON).timestamp() * 1000)
GOOD = {"LOCS": {"dun": {"now": {"when": "24 Dec, 15:43"}}, "car": {"now": {"when": "24 Dec, 15:43"}}},
        "AIR": {"when": "24 Dec, 15:00"}, "FLOODS": {"asofMs": ms(2026, 12, 24, 15, 43)},
        "SPILLS": {"asofMs": ms(2026, 12, 24, 15, 43)},
        "TIDES": {"dundee": {"2026-12-24": [], "2026-12-30": []}, "arbroath": {"2026-12-24": [], "2026-12-30": []}}}


def case(**change):
    return w.stale("tayside", {**copy.deepcopy(GOOD), **change}, NOW)


assert case() == {}
# the real failure: the list last updated on 21 Dec at 17:37
assert case(SPILLS={"asofMs": ms(2026, 12, 21, 17, 37)}) == {"Tayside: storm overflows": "last updated 21 Dec 2026 at 17:37"}
# a normal night is not a failure: last evening's data at 08:55
morning = dt.datetime(2026, 12, 25, 8, 55, tzinfo=w.LON)
assert w.stale("tayside", GOOD, morning) == {}
# one town of two left behind; an old air reading; tides that run out in one place
assert list(case(LOCS={"dun": GOOD["LOCS"]["dun"], "car": {"now": {"when": "22 Dec, 09:00"}}})) == ["Tayside: weather forecast"]
assert list(case(AIR={"last": ms(2026, 11, 22, 9)})) == ["Tayside: air quality"]
assert case(TIDES={"dundee": {"2026-12-30": []}, "arbroath": {"2026-12-24": []}}) == {"Tayside: tide times": "the table ends on 2026-12-24"}
# a time that cannot be read is reported, never passed over
assert case(SPILLS={}) == {"Tayside: storm overflows": "its time could not be read"}
assert case(AIR=None) == {"Tayside: air quality": "its time could not be read"}
# no year in 'when': over new year, 31 Dec means last year
assert w.from_when("31 Dec, 18:43", dt.datetime(2027, 1, 1, 8, 55, tzinfo=w.LON)).year == 2026

# a missing or broken page file is reported
with tempfile.TemporaryDirectory() as t:
    for a in w.AREAS:
        (Path(t) / a / "weather").mkdir(parents=True)
        (Path(t) / a / "weather/data.json").write_text(json.dumps(GOOD))
    assert w.check(t, NOW) == {}
    (Path(t) / "leeds/weather/data.json").write_text("{")
    (Path(t) / "plymouth/weather/data.json").unlink()
    assert list(w.check(t, NOW)) == ["Plymouth: whole page", "Leeds: whole page"]

# the issue: opened once, quiet while nothing changes, a comment for a new part, closed on recovery
one, two = {"Tayside: storm overflows": "x"}, {"Tayside: storm overflows": "x", "Leeds: air quality": "y"}
verbs = lambda found, issue: [s[0] for s in w.plan(found, issue)]
assert verbs({}, None) == [] and verbs(one, None) == ["open"]
assert verbs(one, {"number": 7, "body": w.body(one)}) == []
assert verbs(two, {"number": 7, "body": w.body(one)}) == ["comment", "edit"]
assert "Tayside" not in w.plan(two, {"number": 7, "body": w.body(one)})[0][-1]["body"]
assert verbs(one, {"number": 7, "body": w.body(two)}) == ["edit"]
assert verbs({}, {"number": 7, "body": w.body(one)}) == ["comment", "close"]

# the whole --issue path, with a stand-in for gh that records each call
with tempfile.TemporaryDirectory() as t:
    fake, log = Path(t) / "gh", Path(t) / "log"
    fake.write_text(f"#!{sys.executable}\nimport json, sys\na = sys.argv[1:]\n"
                    f"open({str(log)!r}, 'a').write(json.dumps([a, sys.stdin.read() if '--input' in a else '']) + '\\n')\n"
                    "print('[]' if 'GET' in a else '{}')\n")
    fake.chmod(0o755)
    (Path(t) / "empty").mkdir()
    r = subprocess.run([sys.executable, str(Path(w.__file__).resolve()), "--issue"], cwd=Path(t) / "empty", text=True,
                       capture_output=True, env={**os.environ, "PATH": f"{t}:{os.environ['PATH']}", "GH_REPO": "o/r"})
    assert r.returncode == 0 and "issue: open" in r.stdout, r
    calls = [json.loads(x) for x in log.read_text().splitlines()]
    assert calls[1][0] == ["api", "-X", "POST", "repos/o/r/issues", "--input", "-"]
    assert json.loads(calls[1][1])["title"] == w.TITLE
print("weather_stale: ok")
