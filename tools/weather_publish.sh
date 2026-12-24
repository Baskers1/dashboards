#!/usr/bin/env bash
# Publish built weather pages from a GitHub Actions run:
#   tools/weather_publish.sh <folder of built pages> <file listing the areas that passed the browser check>
#
# Only index.html and data.json are copied; the photos already on the site stay as they are.
# For now the hourly Claude "Mirror" task writes these same files, so tools/gha_commit.sh is not used here: its
# rebase would hit a conflict. Instead each try starts again from GitHub's latest main and puts the pages on top.
# Never a force-push, and no other file can be in the commit.
# It throws away local changes, so it refuses to run outside a throwaway checkout (GitHub Actions or the test).
# The run's own token starts no other workflow, so checks.yml never sees these commits: the same rules
# (hardening, contact details, valid JSON) are applied here before the push.
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || [ "${WX_TEST:-}" = 1 ] || { echo "only for GitHub Actions" >&2; exit 2; }
built=$(cd "$1" && pwd); ok=$2
tries=${WX_TRIES:-5}; pause=${WX_PAUSE:-5}
known=" east-kent west-herts tayside ammanford plymouth neath-port-talbot leeds harrogate "
areas=()
while read -r a; do
  [ -n "$a" ] || continue
  case "$known" in *" $a "*) areas+=("$a") ;; *) echo "unknown area in the list: $a" >&2; exit 1 ;; esac
done < "$ok"
[ "${#areas[@]}" -gt 0 ] || { echo "no page passed its checks: nothing published"; exit 0; }

for n in $(seq "$tries"); do
  git fetch -q origin main
  git reset -q --hard origin/main
  files=(); pages=()
  for a in "${areas[@]}"; do
    [ -f "$a/weather/index.html" ] || { echo "$a: no weather page on the site to replace" >&2; exit 1; }
    cp "$built/$a/index.html" "$built/$a/data.json" "$a/weather/"
    files+=("$a/weather/index.html" "$a/weather/data.json"); pages+=("$a/weather/index.html")
  done
  # the same clean-up every published page gets, on these folders only
  python3 - "${areas[@]}" <<'PY'
import os, sys
sys.path.insert(0, "tools")
import sync
for a in sys.argv[1:]:
    dst = os.path.join(a, "weather")
    sync.fix_pages(dst)
    bad = sync.check(os.path.join(dst, "index.html")) or sync.check_data(dst)
    if bad:
        sys.exit(f"{a}: {bad}")
PY
  git add -- "${files[@]}"
  if git diff --cached --quiet; then echo "no change: the site already has these pages"; exit 0; fi
  python3 tools/check_contacts.py "${files[@]}"
  python3 tools/check_hardened.py "${pages[@]}"
  git -c user.name="Baskers1" -c user.email="80006080+Baskers1@users.noreply.github.com" \
      commit -q -m "Weather pages $(TZ=Europe/London date '+%Y-%m-%d %H:%M'): ${areas[*]}" -- "${files[@]}"
  [ -z "${WX_TEST_BEFORE_PUSH:-}" ] || bash -c "$WX_TEST_BEFORE_PUSH"   # tests only: lets a rival push first
  if git push -q origin HEAD:main; then echo "published $(git rev-parse --short HEAD) on try $n: ${areas[*]}"; exit 0; fi
  echo "push attempt $n of $tries lost the race; starting again from GitHub's latest" >&2
  sleep "$pause"
done
echo "::error::could not push after $tries attempts" >&2
exit 1
