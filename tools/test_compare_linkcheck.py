#!/usr/bin/env python3
"""Self-test for tools/compare_linkcheck.py (no network)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare_linkcheck as c

ledger = {"urls": {"https://a/dead": {"state": "dead"}, "https://b/cc": {"state": "cant_check"}}}
results = [
    {"url": "https://a/dead", "state": "dead"},                      # agrees
    {"url": "https://b/cc", "state": "works"},                       # better from GitHub
    {"url": "https://c/ok", "state": "works"},                       # not in ledger = works: agrees
    {"url": "https://d/ok", "state": "cant_check", "reason": "403"}, # blocked from GitHub
]
agree, rows = c.compare(ledger, results)
assert sum(agree.values()) == 2, agree
assert [r[0] for r in rows] == ["https://d/ok", "https://b/cc"], rows   # worse first
text = c.report(agree, rows)
assert "4 URLs checked. 2 agree (50.0%). 2 differ, of which 1 look worse from GitHub." in text, text
assert "| https://d/ok | works | cant_check | 403 |" in text, text
print("test_compare_linkcheck.py: all passed")
