#!/bin/bash
# Tests for tools/repo-lock.sh, run in a throwaway folder. Needs macOS (/usr/bin/shlock).
#     bash tools/test_repo_lock.sh
set -u
T=$(mktemp -d /tmp/repolock.XXXX); export REPO_LOCK_FILE="$T/lock"; export REPO_FAIL_LOG="$T/fail.log"
LIB="$(cd "$(dirname "$0")" && pwd)/repo-lock.sh"
pass=0; fail=0
ok() { if [ "$1" = "$2" ]; then echo "PASS $3"; pass=$((pass+1)); else echo "FAIL $3 (got '$1', want '$2')"; fail=$((fail+1)); fi; }
held() { [ -e "$REPO_LOCK_FILE" ] && echo held || echo free; }

# job.sh NAME SECONDS WAIT [skip]: takes the lock, records start/end, holds it for SECONDS
cat > "$T/job.sh" <<EOF
set -euo pipefail
. "$LIB"
repo_lock \$3 \${4:-fail}
echo "\$1 start" >> "$T/events"
sleep \$2
echo "\$1 end" >> "$T/events"
EOF

# 1. Two jobs started together never overlap
bash "$T/job.sh" A 6 60 & bash "$T/job.sh" B 1 60 & wait
first=$(head -1 "$T/events" | cut -d' ' -f1)
ok "$(sed -n 2p "$T/events")" "$first end" "two simultaneous jobs run one after the other"
ok "$(wc -l < "$T/events" | tr -d ' ')" "4" "both jobs completed"
ok "$(held)" "free" "lock released after both"

# 2. Skip mode: a busy repo skips quietly, exit 0, nothing done
: > "$T/events"
bash "$T/job.sh" A 12 60 & sleep 1
out=$(bash "$T/job.sh" ISS 1 5 skip); rc=$?; wait
ok "$rc" "0" "busy repo: skip mode exits 0"
ok "$(grep -c '^ISS' "$T/events")" "0" "busy repo: skipped job did nothing"
echo "$out" | grep -q "skipping this run"; ok "$?" "0" "skip message printed"

# 3. Fail mode gives up with 75 and logs it
bash "$T/job.sh" A 12 60 & sleep 1
bash "$T/job.sh" NPT 1 5 2>/dev/null; rc=$?; wait
ok "$rc" "75" "busy repo: fail mode exits 75"
grep -q "job.sh failed with exit 75" "$REPO_FAIL_LOG"; ok "$?" "0" "failure written to the failure log"

# 4. A job that errors keeps its exit code, releases the lock and is logged
: > "$REPO_FAIL_LOG"
bash -c "set -euo pipefail; . '$LIB'; repo_lock 10; false"; rc=$?
ok "$rc" "1" "erroring job keeps its exit code"
ok "$(held)" "free" "erroring job releases the lock"
ok "$(grep -c 'failed with exit 1' "$REPO_FAIL_LOG")" "1" "erroring job logged"

# 5. A lock left by a dead process is taken over at once (no 45-minute wait)
bash -c 'exit 0' & dead=$!; wait $dead
echo "$dead" > "$REPO_LOCK_FILE"
start=$(date +%s); : > "$T/events"
bash "$T/job.sh" C 0 10; rc=$?
ok "$rc" "0" "dead holder's lock taken over"
ok "$(( $(date +%s) - start < 12 ))" "1" "takeover within seconds, not 45 minutes"

# 6. A live slow holder is never robbed, however long it runs
sleep 30 & live=$!
echo "$live" > "$REPO_LOCK_FILE"
bash "$T/job.sh" D 0 6 2>/dev/null; rc=$?
ok "$rc" "75" "live holder keeps its lock"
ok "$(head -1 "$REPO_LOCK_FILE")" "$live" "live holder's lock untouched"
kill $live 2>/dev/null; rm -f "$REPO_LOCK_FILE"

# 7. A job only removes its own lock
echo 1 > "$REPO_LOCK_FILE"   # pid 1 (launchd) is always alive
bash -c "set -euo pipefail; . '$LIB'; trap _repo_lock_exit EXIT; true"
ok "$(head -1 "$REPO_LOCK_FILE")" "1" "exit trap leaves someone else's lock alone"
rm -f "$REPO_LOCK_FILE"

# 8. Six skips in a row raise an alert; a successful run resets the count
sleep 120 & live=$!; echo "$live" > "$REPO_LOCK_FILE"; : > "$REPO_FAIL_LOG"
for i in 1 2 3 4 5; do bash "$T/job.sh" ISS 0 0 skip >/dev/null; done
bash "$T/job.sh" ISS 0 0 skip 2>/dev/null; rc=$?
ok "$rc" "75" "sixth skip in a row fails"
grep -q "failed with exit 75" "$REPO_FAIL_LOG"; ok "$?" "0" "sixth skip logged"
kill $live 2>/dev/null; rm -f "$REPO_LOCK_FILE"
bash "$T/job.sh" ISS 0 0 skip >/dev/null
ok "$(ls "$T" | grep -c skips)" "0" "successful run resets the skip count"

# 9. A successful job writes nothing to the failure log
: > "$REPO_FAIL_LOG"; bash "$T/job.sh" E 0 10
ok "$(wc -c < "$REPO_FAIL_LOG" | tr -d ' ')" "0" "success leaves no failure entry"

# 10. A job that fails mid-rebase puts the repo back; a rebase that was already there is left alone
mkrepo() {  # mkrepo DIR: a repo whose "rebase side" conflicts with main
  git init -q -b main "$1" && cd "$1" && git config commit.gpgsign false && git config user.email t@t && git config user.name t
  echo base > f && git add f && git commit -qm base && git checkout -qb side && echo side > f && git commit -qam side
  git checkout -q main && echo main > f && git commit -qam main && cd - >/dev/null
}
mkrepo "$T/r1"; : > "$REPO_FAIL_LOG"
(cd "$T/r1" && bash -c "set -euo pipefail; . '$LIB'; repo_lock 10; git rebase -q side" >/dev/null 2>&1); rc=$?
ok "$([ "$rc" -ne 0 ] && echo failed)" "failed" "conflicting pull fails the job"
ok "$([ -d "$T/r1/.git/rebase-merge" ] && echo stuck || echo clean)" "clean" "failed job's own rebase is aborted"
ok "$(grep -c 'git rebase --abort put the repo back' "$REPO_FAIL_LOG")" "1" "abort written to the failure log"
mkrepo "$T/r2"; (cd "$T/r2" && git rebase -q side >/dev/null 2>&1)
(cd "$T/r2" && bash -c "set -euo pipefail; . '$LIB'; repo_lock 10; false" 2>/dev/null)
ok "$([ -d "$T/r2/.git/rebase-merge" ] && echo kept || echo gone)" "kept" "rebase from before the job is left alone"

echo "---"; echo "$pass passed, $fail failed"; rm -rf "$T"; [ "$fail" -eq 0 ]
