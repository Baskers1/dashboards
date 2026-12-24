#!/usr/bin/env python3
"""Warn when part of a published weather page has stopped updating: python3 tools/weather_stale.py [--issue]

Reads <area>/weather/data.json for the eight areas in this checkout, so it sees what readers see, whoever published it.
Run after each build by .github/workflows/weather-trial.yml. Observed failure behind it: Tayside's storm overflow list
stayed at 21 Dec 2026 17:37 for three days while every run was green, because a part that cannot be refreshed keeps its
last good copy and nothing reported it.

--issue keeps one GitHub issue in step: opens it, comments when another part joins, closes it when all have recovered.
An issue, because a failed run is easy to miss. The text holds only area names, part names and times (public repo).
Without --issue it prints what it would report. Exit 0 either way; non-zero only if the check itself breaks.
"""
import datetime as dt, json, os, re, subprocess, sys
from pathlib import Path
from zoneinfo import ZoneInfo

AREAS = {"east-kent": "East Kent", "west-herts": "West Herts", "tayside": "Tayside", "ammanford": "Ammanford",
         "plymouth": "Plymouth", "neath-port-talbot": "Neath Port Talbot", "leeds": "Leeds", "harrogate": "Harrogate"}
PARTS = {"LOCS": "weather forecast", "AIR": "air quality", "RIVERS": "river levels", "FLOODS": "flood warnings",
         "SPILLS": "storm overflows", "RELEASES": "bathing water releases", "TIDES": "tide times", "TIDEX": "extra tide times"}
MAX_AGE = dt.timedelta(hours=24)  # nothing is collected overnight, so 14 hours is normal at 08:55
LON = ZoneInfo("Europe/London")
TITLE = "Weather pages: some information has stopped updating"
OWNER = "Baskers1"


def from_ms(v):
    return dt.datetime.fromtimestamp(v / 1000, LON)


def from_when(s, now):
    """'24 Dec, 15:23' (London, no year): the latest year that is not in the future."""
    for year in (now.year + 1, now.year, now.year - 1):
        try:
            t = dt.datetime.strptime(f"{year} {s}", "%Y %d %b, %H:%M").replace(tzinfo=LON)
        except ValueError:  # 29 Feb in another year
            continue
        if t <= now + dt.timedelta(hours=1):
            return t
    raise ValueError("time not readable")


def last_day(v):
    """Last date in a tide table, which may be keyed by date or by place and then date."""
    days = [k for k in v if re.fullmatch(r"\d{4}-\d\d-\d\d", k)]
    return max(days) if days else min(last_day(x) for x in v.values())


def updated(part, v, now):
    """When this part was last refreshed. A part with no time we know how to read raises."""
    if part == "LOCS":
        return min(from_when(p["now"]["when"], now) for p in (v.values() if isinstance(v, dict) else v))
    if part == "AIR":
        return from_ms(v["last"]) if "last" in v else from_when(v["when"], now)
    return from_ms(v["asofMs"])


def stale(area, data, now):
    """{key: sentence} for each part that has stopped updating."""
    out = {}
    for part in PARTS:
        if part not in data:
            continue
        label = f"{AREAS[area]}: {PARTS[part]}"
        try:
            if part in ("TIDES", "TIDEX"):
                end = last_day(data[part])
                if end <= now.date().isoformat():
                    out[label] = f"the table ends on {end}"
            else:
                t = updated(part, data[part], now)
                if now - t > MAX_AGE:
                    out[label] = f"last updated {t.day} {t:%b %Y at %H:%M}"
        except (KeyError, TypeError, ValueError, AttributeError):
            out[label] = "its time could not be read"
    return out


def check(root, now):
    out = {}
    for area in AREAS:
        try:
            data = json.loads((Path(root) / area / "weather" / "data.json").read_text(encoding="utf-8"))
            if "LOCS" not in data:
                raise ValueError
        except (OSError, ValueError):
            out[f"{AREAS[area]}: whole page"] = "its data file is missing or could not be read"
            continue
        out.update(stale(area, data, now))
    return out


def lines(found):
    return "\n".join(f"- **{k}**: {v}" for k, v in found.items())


def body(found):
    return (f"@{OWNER} These parts of the weather pages have not updated for over 24 hours. "
            f"The pages still show the last good copy.\n\n{lines(found)}\n\n"
            "**What to do:** ask Claude to look into this issue.\n\n"
            "Checked after each weather build. This issue closes itself when everything is updating again.")


def keys(text):
    return set(re.findall(r"^- \*\*(.+?)\*\*:", text, re.M))


def plan(found, issue):
    """What to do, as (verb, method, path under issues, fields). issue is the open one ({number, body}) or None."""
    if not issue:
        return [("open", "POST", "", {"title": TITLE, "assignees": [OWNER], "body": body(found)})] if found else []
    n = f"/{issue['number']}"
    if not found:
        return [("comment", "POST", n + "/comments", {"body": "Everything is updating again."}),
                ("close", "PATCH", n, {"state": "closed", "state_reason": "completed"})]
    before = keys(issue["body"] or "")
    if set(found) == before:
        return []
    steps = []
    new = {k: v for k, v in found.items() if k not in before}
    if new:  # a comment sends a notification; an edit does not
        steps.append(("comment", "POST", n + "/comments", {"body": f"@{OWNER} Also stopped updating:\n\n{lines(new)}"}))
    return steps + [("edit", "PATCH", n, {"body": body(found)})]


def api(method, path, fields=None):
    cmd = ["gh", "api", "-X", method, f"repos/{os.environ['GH_REPO']}/issues{path}"] + (["--input", "-"] if fields else [])
    return json.loads(subprocess.run(cmd, check=True, stdout=subprocess.PIPE, text=True,
                                     input=json.dumps(fields) if fields else None).stdout)


def main(argv):
    found = check(".", dt.datetime.now(LON))
    for k, v in found.items():
        print(f"::warning::{k}: {v}")
    if not found:
        print("every part of every weather page is updating")
    if "--issue" in argv:
        mine = [i for i in api("GET", "?state=open&per_page=100&creator=github-actions%5Bbot%5D") if i["title"] == TITLE]
        for verb, *call in plan(found, mine[0] if mine else None):
            api(*call)
            print("issue:", verb)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
