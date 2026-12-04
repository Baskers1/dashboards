#!/usr/bin/env python3
"""Run a command and refuse to show its output if any line looks private.

Usage:  python3 tools/log_guard.py -- <command> [args...]

Sarah's rule: no log may ever print anything private. Actions logs on this public repo can be read
by anyone, so every scheduled job that could echo fetched text runs through this guard.

How it works:
- The command runs with stdout and stderr captured together, so nothing reaches the log directly.
- Every line is checked against PATTERNS below (emails, phone numbers, keys, tokens, passwords).
- No match: the output is printed unchanged and the guard exits with the command's own exit code.
- Any match: NONE of the output is printed. The guard prints only the line numbers and the pattern
  names that matched (never the text), and exits 3 so the run goes red.

`scan(text)` is the same check for other code, for example to vet a file before it is published.
"""
import re, subprocess, sys

# (name, compiled pattern). Names are printed; the matched text never is.
PATTERNS = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("uk-phone", re.compile(r"(?<![\d.])(?:\+44\s?\(?0?\)?\s?|0)(?:\d[\s-]?){9,10}(?![\d.])")),
    ("intl-phone", re.compile(r"(?<![\w.])\+\d{1,3}[\s-]?\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}(?!\d)")),
    ("github-token", re.compile(r"\b(?:gh[opusr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("api-key", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,})")),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{10,}")),
    ("secret-assignment", re.compile(
        r"(?i)\b(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|token|secret|password|passwd|pwd)\b"
        r"\s*[=:]\s*['\"]?[^\s'\"&]{6,}")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    # GitHub prints *** where it masked a registered secret: a secret reached the output.
    ("masked-secret", re.compile(r"\*\*\*")),
]


def scan(text):
    """[(line number, pattern name)] for every line that matches a pattern; empty means clean."""
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for name, rx in PATTERNS:
            if rx.search(line):
                hits.append((n, name))
    return hits


def main(argv):
    if "--" not in argv or argv.index("--") == len(argv) - 1:
        print("usage: log_guard.py -- <command> [args...]", file=sys.stderr)
        return 64
    cmd = argv[argv.index("--") + 1:]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = p.stdout.decode("utf-8", "replace")
    hits = scan(out)
    if hits:
        shown = ", ".join(f"line {n}: {name}" for n, name in hits[:20])
        print(f"::error::log guard withheld all {len(out.splitlines())} lines of output from "
              f"{cmd[0]} because some looked private ({shown}). Exit code was {p.returncode}.")
        return 3
    sys.stdout.write(out)
    return p.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
