#!/usr/bin/env bash
# Tests for tools/sky_publish.sh in throwaway repos. Touches no real checkout, GitHub or log.
# Usage: bash tools/test_sky_publish.sh      (any OS; the macOS lock program is replaced by a stand-in)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
PY=$(command -v python3); pass=0; bad=0
export GIT_CONFIG_GLOBAL="$T/gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name t; git config --global user.email t@example.invalid; git config --global init.defaultBranch main
today=$("$PY" -c 'import datetime as d; t=d.date.today(); print(f"{t:%A} {t.day} {t:%B %Y}")')

mkdir -p "$T/bin"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/osascript"
cat > "$T/bin/shlock" <<'E'
#!/bin/sh
# stand-in for macOS shlock: -f FILE -p PID
[ -e "$2" ] && kill -0 "$(head -1 "$2")" 2>/dev/null && exit 1
echo "$4" > "$2"
E
chmod +x "$T/bin/"*

fresh() {   # a new GitHub stand-in, this Mac's checkout, a rival's checkout and a new build
  rm -rf "$T/w"; mkdir -p "$T/w/build/leeds" "$T/w/build/dundee"; cd "$T/w"
  git init -q --bare hub.git; git clone -q hub.git mac 2>/dev/null; cd mac
  mkdir -p tools sky/leeds sky/dundee; cp "$HERE/sky_publish.sh" "$HERE/repo-lock.sh" tools/
  cat > tools/sync.py <<'E'
import os, pathlib
for p in pathlib.Path("sky").glob("*/index.html"):
    s = p.read_text()
    if "dash-guard" not in s: p.write_text('<meta http-equiv="Content-Security-Policy"><script id="dash-guard"></script>\n' + s)
if os.environ.get("BAD_HARDEN"): pathlib.Path("other.txt").write_text("changed")
E
  for t in leeds dundee; do echo old > sky/$t/index.html; done; echo x > other.txt
  "$PY" tools/sync.py; git add -A; git commit -qm start; git push -q origin HEAD:main
  cd ..; git clone -q hub.git rival
  for t in leeds dundee; do echo "<p>$today · updated 07:53</p>" > build/$t/dashboard.html; done
}
run() {
  ( cd "$T/w/mac" && PATH="$T/bin:$PATH" SKY_REPO="$T/w/mac" SKY_BUILD="$T/w/build" SKY_PYTHON="$PY" SKY_TOWNS="leeds dundee" \
    SKY_PAUSE=0 SKY_LOCK_WAIT="${WAIT:-0}" REPO_SHLOCK="$T/bin/shlock" REPO_LOCK_FILE="$T/w/lock" REPO_FAIL_LOG="$T/w/fail.log" \
    bash tools/sky_publish.sh "${SLOT:-morning}" ) > "$T/out" 2>&1; rc=$?
}
ok() { if eval "$2"; then pass=$((pass+1)); echo "ok   $1"; else bad=$((bad+1)); echo "FAIL $1"; sed 's/^/     /' "$T/out"; fi; }
mac() { git -C "$T/w/mac" "$@"; }
clean() { [ "$(mac symbolic-ref --short HEAD)" = main ] && [ -z "$(mac status --porcelain -uno)" ] && [ ! -e "$T/w/lock" ] && [ ! -e "$T/w/mac/.git/rebase-merge" ]; }
level() { mac fetch -q; [ "$(mac rev-parse HEAD)" = "$(mac rev-parse origin/main)" ]; }
said() { tail -1 "$T/out" | grep -q "^RESULT: $1"; }
RIVAL="cd '$T/w/rival' && git pull -q && date +%s%N >> iss.txt && git add iss.txt && git commit -qm iss && git push -q"

fresh; run
ok "publishes" '[ $rc = 0 ] && said "PUBLISHED .* on try 1" && clean && level && mac show origin/main:sky/leeds/index.html | grep -q "$today"'
ok "prints each page's date and time" 'grep -q "^leeds: $today · updated 07:53$" "$T/out" && grep -q "^dundee: $today · updated 07:53$" "$T/out"'
fresh; SLOT=evening run
ok "evening commit message" '[ $rc = 0 ] && mac log -1 --format=%s | grep -q "evening$"'
fresh; SKY_TEST_BEFORE_PUSH="[ -e '$T/w/once' ] || { touch '$T/w/once'; $RIVAL; }" run
ok "loses one race, then publishes" '[ $rc = 0 ] && said "PUBLISHED .* on try 2" && clean && level && mac cat-file -e origin/main:iss.txt'
fresh; SKY_TEST_BEFORE_PUSH="echo x >> '$T/w/n'; [ \$(wc -l < '$T/w/n') -gt 4 ] || { $RIVAL; }" run
ok "loses four races, publishes on the fifth" '[ $rc = 0 ] && said "PUBLISHED .* on try 5" && clean && level'
fresh; SKY_TEST_BEFORE_PUSH="$RIVAL" run
ok "loses every race: fails and leaves nothing behind" '[ $rc != 0 ] && said "FAILED (git push" && clean && [ "$(mac rev-list --count origin/main..HEAD)" = 0 ]'
run
ok "the next run after that failure publishes" '[ $rc = 0 ] && said PUBLISHED && clean && level'
fresh; rm -rf "$T/w/build/dundee"; run
ok "one town missing: publishes none" '[ $rc != 0 ] && said "FAILED (dundee" && clean && ! mac show origin/main:sky/leeds/index.html | grep -q "$today"'
fresh; echo "<p>Monday 1 January 2024</p>" > "$T/w/build/leeds/dashboard.html"; run
ok "page dated another day is refused" '[ $rc != 0 ] && said "FAILED (leeds: built page is not dated" && clean'
fresh; touch -t 202401010000 "$T/w/build/leeds/dashboard.html"; run
ok "page from an earlier run is refused" '[ $rc != 0 ] && said "FAILED (leeds: built page is more than" && clean'
fresh; echo mine >> "$T/w/mac/other.txt"; run
ok "someone's edit is left alone" '[ $rc != 0 ] && said "FAILED (checkout: tracked" && grep -q mine "$T/w/mac/other.txt"'
fresh; (cd "$T/w/mac" && echo mine >> other.txt && git commit -qam theirs); was=$(mac rev-parse HEAD); run
ok "someone's unsent commit is left alone" '[ $rc != 0 ] && said "FAILED (git pull" && [ "$(mac rev-parse HEAD)" = "$was" ]'
fresh; mac checkout -q --detach; run
ok "not on main is refused" '[ $rc != 0 ] && said "FAILED (checkout: not on"'
fresh; BAD_HARDEN=1 run
ok "hardening touching other files is refused and undone" '[ $rc != 0 ] && said "FAILED (hardening changed" && clean && grep -q "^x$" "$T/w/mac/other.txt"'
fresh; mkdir -p "$T/w/mac/.git/hooks"; printf '#!/bin/sh\necho "error: 1Password: test" >&2; exit 1\n' > "$T/w/mac/.git/hooks/pre-commit"; chmod +x "$T/w/mac/.git/hooks/pre-commit"; run
ok "failed commit is undone" '[ $rc != 0 ] && said "FAILED (git commit" && clean && level'
fresh; echo $$ > "$T/w/lock"; run
ok "busy lock: stops, touches nothing, keeps the other job's lock" '[ $rc = 75 ] && [ "$(cat "$T/w/lock")" = $$ ] && level'
echo "$pass passed, $bad failed"; [ "$bad" = 0 ]
