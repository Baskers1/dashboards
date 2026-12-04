"""Self-check for log_guard.py (no network): python3 tools/test_log_guard.py

Every private-looking sample below is constructed for this test. None of them is a real address,
number or key.
"""
import importlib.util, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("g", os.path.join(HERE, "log_guard.py"))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

# constructed private-looking lines, each must be caught by the named pattern
BAD = {
    "example.person@example.org wrote": "email",
    "call 07700 900123 tonight": "uk-phone",
    "call 07700900123": "uk-phone",
    "office +44 20 7946 0000": "uk-phone",
    "office 020 7946 0000": "uk-phone",
    "token ghp_" + "a" * 36: "github-token",
    "pat github_pat_" + "B" * 30: "github-token",
    "key sk-" + "c" * 30: "api-key",
    "aws AKIA" + "D" * 16: "api-key",
    "Authorization: Bearer abcdefghijklmnop": "bearer",
    "https://example.org/x?api_key=abcdef123456": "secret-assignment",
    "password: hunter2hunter2": "secret-assignment",
    "-----BEGIN OPENSSH PRIVATE KEY-----": "private-key",
    "using token ***": "masked-secret",
}
for line, want in BAD.items():
    got = {name for _, name in g.scan(line)}
    assert want in got, (line, got)

# lines our own jobs really print: none may trip the guard
GOOD = [
    "saved data/sky/ramsgate.json | failed: []",
    "ramsgate: daily 2026-12-04 ok, weather ok, 3 planets, 2 passes",
    "pushed 0092c79",
    "no change",
    "2026-12-04T10:50:55Z Kp 4.67 at 51.335,1.418 alt -3.994",
    "ISS position 2026-12-04 10:22",
    "[main 1276111c] Sky data 2026-12-04 17:05",
    "::warning::7timer failed for dundee: HTTP Error 503: Service Unavailable",
    "open-meteo cloud_cover_low=100 visibility=24140.0",
    "push attempt 1 lost the race; rebasing on origin/main",
    "token budget: 120 calls",
]
for line in GOOD:
    assert g.scan(line) == [], (line, g.scan(line))

# the wrapper: clean output passes through with the command's exit code
py = sys.executable
p = subprocess.run([py, os.path.join(HERE, "log_guard.py"), "--", py, "-c", "print('all fine'); raise SystemExit(5)"],
                   capture_output=True, text=True)
assert p.returncode == 5 and p.stdout == "all fine\n", (p.returncode, p.stdout)

# a private line withholds ALL output, names only line number + pattern, and fails the run
p = subprocess.run([py, os.path.join(HERE, "log_guard.py"), "--", py, "-c",
                    "print('first line is fine', flush=True); import sys; print('mail example.person@example.org', file=sys.stderr)"],
                   capture_output=True, text=True)
assert p.returncode == 3, p.returncode
assert "example.org" not in p.stdout + p.stderr and "first line is fine" not in p.stdout, p.stdout
# (the child flushes, so its two lines arrive in order; on CI an unflushed stdout came after stderr)
assert "line 2: email" in p.stdout, p.stdout

# no command given
p = subprocess.run([py, os.path.join(HERE, "log_guard.py")], capture_output=True, text=True)
assert p.returncode == 64

print("log_guard: all checks passed")
