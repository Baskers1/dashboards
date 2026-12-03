#!/usr/bin/env python3
"""Compare a link-check run against the committed ledger, for the report-only GitHub run.

    python3 tools/compare_linkcheck.py data/link-ledger.json ~/.cache/linkcheck/results-<date>.jsonl

The ledger (written by the iMac's weekly run) keeps only URLs that are not "works", so a URL
missing from it counts as "works". Prints a Markdown summary: how many URLs agree, and every
URL whose state differs, worst first. The case to watch is "works on the iMac, not here":
that is a site blocking GitHub's addresses, and moving the check would wrongly flag it.
Changes nothing.
"""
import json, sys
from collections import Counter

ORDER = {"works": 0, "cant_check": 1, "dead": 2}


def compare(ledger, results):
    imac = {u: e["state"] for u, e in ledger.get("urls", {}).items()}
    rows, agree = [], Counter()
    for r in results:
        u, here = r["url"], r["state"]
        there = imac.get(u, "works")
        if here == there:
            agree[here] += 1
        else:
            rows.append((u, there, here, r.get("reason", "")))
    rows.sort(key=lambda x: (-(ORDER[x[2]] - ORDER[x[1]]), x[0]))
    return agree, rows


def report(agree, rows):
    total = sum(agree.values()) + len(rows)
    worse = [x for x in rows if ORDER[x[2]] > ORDER[x[1]]]
    out = ["## Link check from GitHub compared with the iMac's ledger", "",
           f"{total} URLs checked. {sum(agree.values())} agree ({100 * sum(agree.values()) / max(1, total):.1f}%). "
           f"{len(rows)} differ, of which {len(worse)} look worse from GitHub.", "",
           "| URL | iMac | GitHub | reason |", "| --- | --- | --- | --- |"]
    out += [f"| {u} | {a} | {b} | {r} |" for u, a, b, r in rows[:200]]
    if len(rows) > 200:
        out.append(f"\n…and {len(rows) - 200} more.")
    return "\n".join(out) + "\n"


def main(argv):
    ledger = json.load(open(argv[0], encoding="utf-8"))
    results = [json.loads(line) for line in open(argv[1], encoding="utf-8") if line.strip()]
    sys.stdout.write(report(*compare(ledger, results)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
