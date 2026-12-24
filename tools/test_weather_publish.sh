#!/usr/bin/env bash
# Self-test for tools/weather_publish.sh. Offline: a local bare repo stands in for GitHub.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
fail() { echo "FAIL: $1"; exit 1; }
export WX_TEST=1 WX_PAUSE=0 GIT_CONFIG_GLOBAL=/dev/null
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t

git init -q --bare -b main "$t/remote.git"
git clone -q "$t/remote.git" "$t/site" 2>/dev/null
cd "$t/site"
cp -r "$root/tools" . && mkdir -p data && cp "$root"/data/link-ledger.json data/
for a in leeds harrogate; do mkdir -p $a && cp -r "$root/$a/weather" $a/; done
echo x > other.txt; git add -A; git commit -qm init; git push -q origin HEAD:main
git clone -q "$t/remote.git" "$t/rival"

# Built pages: the served ones without their hardening, with a marker in the data.
for a in leeds harrogate; do
  mkdir -p "$t/built/$a"
  python3 - "$a" "$t/built/$a" <<'PY'
import json, re, sys
a, out = sys.argv[1:]
h = open(f"{a}/weather/index.html", encoding="utf-8").read()
h = re.sub(r'<script id="dash-guard">.*?</script>', "", h, flags=re.S)
h = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", h)
assert 'dash-guard"' not in h
open(f"{out}/index.html", "w", encoding="utf-8").write(h)
d = json.load(open(f"{a}/weather/data.json", encoding="utf-8")); d["marker"] = "one"
json.dump(d, open(f"{out}/data.json", "w", encoding="utf-8"))
PY
done
run() { bash tools/weather_publish.sh "$t/built" "$t/ok" 2>&1; }
remote() { git fetch -q origin; git show "origin/main:$1"; }

# 1. Only an area on the list is published, hardened; photos and other files are untouched.
echo leeds > "$t/ok"
out=$(run) || fail "publish: $out"
remote leeds/weather/data.json | grep -q '"marker"' || fail "leeds data not published"
remote harrogate/weather/data.json | grep -q '"marker"' && fail "harrogate was not on the list but was published"
remote leeds/weather/index.html > "$t/p.html"
grep -q 'id="dash-guard"' "$t/p.html" && grep -q Content-Security-Policy "$t/p.html" || fail "page not hardened"
[ -z "$(git diff --name-only origin/main~1 origin/main | grep -vE '^leeds/weather/(index.html|data.json)$')" ] || fail "other files in the commit"

# 2. Same pages again: no commit.
before=$(git rev-parse origin/main); out=$(run); echo "$out" | grep -q "no change" || fail "expected no change: $out"
git fetch -q origin; [ "$(git rev-parse origin/main)" = "$before" ] || fail "empty commit pushed"

# 3. The Mirror task pushes THE SAME file, and another job another file, mid-publish: ours still lands, theirs is kept.
sed -i 's/"marker": "one"/"marker": "two"/' "$t/built/leeds/data.json"
export WX_TEST_BEFORE_PUSH="[ -e $t/raced ] || { touch $t/raced; cd $t/rival; git pull -q; echo '{\"rival\":1}' > leeds/weather/data.json; echo y > other.txt; git commit -qam rival; git push -q origin HEAD:main; }"
out=$(run) || fail "race: $out"; unset WX_TEST_BEFORE_PUSH
echo "$out" | grep -q "on try 2" || fail "expected a second try: $out"
remote leeds/weather/data.json | grep -q '"two"' || fail "our data lost the race"
[ "$(remote other.txt)" = y ] || fail "the other job's commit was lost"

# 4. Broken data is not published.
before=$(git rev-parse origin/main)
cp "$t/built/leeds/data.json" "$t/keep.json"; echo '{broken' > "$t/built/leeds/data.json"
out=$(run) && fail "broken data was accepted"
cp "$t/keep.json" "$t/built/leeds/data.json"
# 5. An unknown area name stops it; an empty list publishes nothing and is not an error.
echo ../../etc > "$t/ok"; out=$(run) && fail "unknown area accepted"
: > "$t/ok"; out=$(run) || fail "empty list should not fail: $out"
git fetch -q origin; [ "$(git rev-parse origin/main)" = "$before" ] || fail "something was pushed in tests 4-5"
# 6. It refuses to run on a person's own checkout.
out=$(env -u WX_TEST -u GITHUB_ACTIONS bash tools/weather_publish.sh "$t/built" "$t/ok" 2>&1) && fail "ran outside Actions"
echo "test_weather_publish.sh: all passed"
