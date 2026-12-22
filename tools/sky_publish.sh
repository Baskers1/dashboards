#!/usr/bin/env bash
# tools/sky_publish.sh -- publish the ten built Night Sky pages, all ten or none.
# Usage: tools/sky_publish.sh morning|evening
#
# Run by the two scheduled tasks "Sky dashboards morning/evening refresh (Mac)" after they have built
# every town. It only publishes: the pages must already be in dashboards-source/sky/work/<town>/.
#
# Why this is a script: on 21 Dec 2026 a push lost the race to other jobs twice, the task stopped with
# its commit left behind, and the next two refreshes could not pull. So this script:
#   - holds the shared lock (tools/repo-lock.sh) for the whole publish, which separate shell calls cannot;
#   - after a failed push, removes its own commit, takes GitHub's latest and publishes again (5 tries).
#     It never rebases, merges or force-pushes, so it cannot leave a half-finished rebase;
#   - on any failure, leaves the checkout as it found it, so the next run starts clean.
#
# It refuses to start if the checkout is not on main, has edited tracked files, or holds unsent commits:
# those belong to someone else. The last line is always "RESULT: PUBLISHED ..." or "RESULT: FAILED ...".
set -uo pipefail

SLOT="${1:-}"
REPO="${SKY_REPO:-$HOME/dashboards}"
BUILD="${SKY_BUILD:-$HOME/dashboards-source/sky/work}"
PY="${SKY_PYTHON:-/Users/baskersimac/.pyenv/versions/3.13.15/bin/python3}"
TRIES="${SKY_TRIES:-5}"
PAUSE="${SKY_PAUSE:-15}"
LOCK_WAIT="${SKY_LOCK_WAIT:-1200}"
TOWNS="${SKY_TOWNS:-ramsgate ammanford dundee carnoustie rickmansworth plymouth neath port-talbot leeds harrogate}"

RESULT="FAILED (stopped unexpectedly)"
BASE=""      # the commit this attempt started from; set only while our own changes may be in the checkout
MINE=""      # our commit, once made

case "$SLOT" in
  morning) MSG="Refresh sky dashboards $(date +%F)" ;;
  evening) MSG="Refresh sky dashboards $(date +%F) evening" ;;
  *) echo "RESULT: FAILED (usage: sky_publish.sh morning|evening)"; exit 2 ;;
esac

# Take our own changes out again. Only ever moves back to the commit this attempt started from, and only
# if HEAD is that commit or the one we made on top of it.
undo() {
  local head
  [ -n "$BASE" ] || return 0
  head=$(git rev-parse HEAD)
  if [ "$head" = "$BASE" ] || { [ -n "$MINE" ] && [ "$head" = "$MINE" ]; }; then
    git reset -q --hard "$BASE" || return 1
    BASE=""; MINE=""
  else
    echo "HEAD is $head, which this script did not make; leaving the checkout alone" >&2
    return 1
  fi
}

finish() {
  local rc=$?
  undo || RESULT="$RESULT; the checkout could not be put back, see above"
  echo "RESULT: $RESULT"
  return "$rc"
}

fail() { RESULT="FAILED ($1)"; exit 1; }

cd "$REPO" || { echo "RESULT: FAILED (no folder $REPO)"; exit 1; }
# shellcheck source=/dev/null
. "$REPO/tools/repo-lock.sh" || { echo "RESULT: FAILED (tools/repo-lock.sh missing)"; exit 1; }
repo_lock "$LOCK_WAIT"
trap 'finish; _repo_lock_exit' EXIT

# --- the checkout must be ours to use
[ "$(git symbolic-ref -q --short HEAD)" = "main" ] || fail "checkout: not on the main branch"
[ -z "$(git status --porcelain --untracked-files=no)" ] || {
  git status --short --untracked-files=no
  fail "checkout: tracked files already have edits that are not ours"
}

# --- every page must be new, dated today and built in the last 90 minutes
today=$("$PY" -c 'import datetime as d; t=d.date.today(); print(f"{t:%A} {t.day} {t:%B %Y}")') || fail "python: $PY"
for t in $TOWNS; do
  page="$BUILD/$t/dashboard.html"
  [ -s "$page" ] || fail "$t: no built page"
  [ -n "$(find "$page" -mmin -90)" ] || fail "$t: built page is more than 90 minutes old"
  grep -q "$today" "$page" || fail "$t: built page is not dated $today"
done

n=1
while :; do
  git fetch -q origin main || fail "git fetch: could not reach GitHub"
  git merge -q --ff-only origin/main || fail "git pull: this Mac holds commits that are not on GitHub"
  [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || fail "git pull: this Mac holds commits that are not on GitHub"
  BASE=$(git rev-parse HEAD)

  paths=()
  for t in $TOWNS; do
    cp "$BUILD/$t/dashboard.html" "sky/$t/index.html" || fail "$t: copy"
    paths+=("sky/$t/index.html")
  done
  "$PY" tools/sync.py --harden-only || fail "hardening: tools/sync.py --harden-only"
  git add -- "${paths[@]}" || fail "git add"
  git diff --quiet || { git status --short --untracked-files=no; fail "hardening changed files other than the sky pages"; }
  for t in $TOWNS; do
    [ "$(grep -c 'id="dash-guard"' "sky/$t/index.html")" = 1 ] || fail "$t: page has no dash-guard"
    grep -q 'Content-Security-Policy' "sky/$t/index.html" || fail "$t: page has no Content-Security-Policy"
  done
  git diff --cached --quiet && fail "nothing changed: GitHub already has these exact pages"
  git -c user.name="Baskers1" -c user.email="80006080+Baskers1@users.noreply.github.com" \
      commit -q -m "$MSG" || fail "git commit"
  MINE=$(git rev-parse HEAD)

  [ -z "${SKY_TEST_BEFORE_PUSH:-}" ] || bash -c "$SKY_TEST_BEFORE_PUSH"   # tests only: lets a rival push first
  git push -q origin HEAD:main && break

  # The push can land even though the reply was lost, so ask GitHub before trying again.
  if git fetch -q origin main && git merge-base --is-ancestor "$MINE" origin/main; then break; fi
  echo "push attempt $n of $TRIES failed" >&2
  undo || fail "could not take our own commit back out"
  [ "$n" -lt "$TRIES" ] || fail "git push: failed $TRIES times, see above"
  n=$((n + 1))
  sleep "$PAUSE"
done

# --- prove it: GitHub must hold exactly these pages
sha=$MINE
BASE=""; MINE=""      # it is on GitHub now, so there is nothing to undo
git fetch -q origin main || fail "pushed $sha, but could not read GitHub back to check"
for t in $TOWNS; do
  [ "$(git rev-parse "$sha:sky/$t/index.html")" = "$(git rev-parse "origin/main:sky/$t/index.html")" ] || fail "$t: GitHub's copy differs after the push"
  stamp=$(grep -oE "${today}[^<]*" "sky/$t/index.html" | head -1)
  [ -n "$stamp" ] || fail "$t: pushed, but the page shows no date"
  echo "$t: $stamp"
done
RESULT="PUBLISHED $(git rev-parse --short "$sha") on try $n"
exit 0
