# tools/repo-lock.sh -- sourced (not run) by the jobs that pull, commit and push in ~/dashboards:
# iss-update.sh, donki-update.sh, npt-social-update.sh and linkcheck-update.sh.
#
# Why: on 2 Dec 2026 the ISS job committed at 06:23:06 while the NPT social job was mid-pull, and the
# pull aborted ("fetch updated the current branch head ... local changes to data/orbit.json").
# Only one of these jobs may touch the working tree at a time.
#
# Use, straight after `cd "$HOME/dashboards"`:
#     . "$HOME/dashboards/tools/repo-lock.sh"
#     repo_lock 2700          # wait up to 45 minutes for another job, then fail
#     repo_lock 120 skip      # wait up to 2 minutes, then skip this run quietly (ISS)
#
# The lock is a file holding the owner's process id, taken with macOS's own /usr/bin/shlock. shlock is
# atomic, and it clears a lock whose process is no longer running, so a job killed outright (or a
# reboot) never blocks the others. A slow job that is still running keeps its lock however long it takes.
# The lock is removed when the job exits, but only by the job that owns it.
# A job that exits non-zero, or that has to skip 6 runs in a row, is written to
# ~/Library/Logs/dashboards-job-failures.log and raises a macOS notification.

REPO_LOCK_FILE="${REPO_LOCK_FILE:-$HOME/dashboards/.git/dashboards-job.lock}"
REPO_FAIL_LOG="${REPO_FAIL_LOG:-$HOME/Library/Logs/dashboards-job-failures.log}"
REPO_SHLOCK="${REPO_SHLOCK:-/usr/bin/shlock}"
REPO_SKIP_LIMIT=6

_repo_lock_owner() {
  local pid
  pid=$(head -1 "$REPO_LOCK_FILE" 2>/dev/null || true)
  if [ -n "$pid" ]; then echo "pid $pid ($(ps -o comm= -p "$pid" 2>/dev/null || echo 'not running'))"; else echo "unknown job"; fi
}

_repo_rebase_in_progress() {
  local d
  d=$(git rev-parse --git-dir 2>/dev/null) || return 1
  [ -d "$d/rebase-merge" ] || [ -d "$d/rebase-apply" ]
}

_repo_lock_exit() {
  local rc=$?
  # A pull that stops halfway (22 Dec 2026: 1Password could not sign a commit mid-rebase) used to
  # leave ~/dashboards stuck in "rebase in progress", and every later job failed until it was fixed
  # by hand. If this job failed and left a rebase that was not there when it took the lock, undo it.
  # --autostash work is put back by the abort. The job still fails and is still logged below.
  if [ "$rc" -ne 0 ] && [ "${REPO_REBASE_BEFORE:-1}" = 0 ] && _repo_rebase_in_progress; then
    if git rebase --abort >/dev/null 2>&1; then
      echo "$(date '+%F %T') $(basename "$0"): a pull stopped halfway; git rebase --abort put the repo back" >> "$REPO_FAIL_LOG" || true
    else
      echo "$(date '+%F %T') $(basename "$0"): a pull stopped halfway and git rebase --abort failed; fix by hand" >> "$REPO_FAIL_LOG" || true
    fi
  fi
  if [ "$(head -1 "$REPO_LOCK_FILE" 2>/dev/null || true)" = "$$" ]; then rm -f "$REPO_LOCK_FILE"; fi
  if [ "$rc" -ne 0 ]; then
    mkdir -p "$(dirname "$REPO_FAIL_LOG")" || true
    echo "$(date '+%F %T') $(basename "$0") failed with exit $rc" >> "$REPO_FAIL_LOG" || true
    if command -v osascript >/dev/null 2>&1; then
      osascript -e "display notification \"$(basename "$0") failed with exit $rc\" with title \"Dashboards job failed\"" >/dev/null 2>&1 || true
    fi
  fi
  return "$rc"
}

repo_lock() {
  local wait_max="${1:-2700}" when_busy="${2:-fail}" waited=0 skips
  local skip_file="$REPO_LOCK_FILE.skips.$(basename "$0")"
  trap _repo_lock_exit EXIT
  if [ ! -x "$REPO_SHLOCK" ]; then
    echo "$REPO_SHLOCK is missing; cannot take the repo lock" >&2
    exit 70
  fi
  until "$REPO_SHLOCK" -f "$REPO_LOCK_FILE" -p $$; do
    if [ "$waited" -ge "$wait_max" ]; then
      if [ "$when_busy" = "skip" ]; then
        skips=$(( $(cat "$skip_file" 2>/dev/null || echo 0) + 1 ))
        echo "$skips" > "$skip_file"
        if [ "$skips" -ge "$REPO_SKIP_LIMIT" ]; then
          echo "$(date '+%F %T') repo busy for $skips runs in a row (held by $(_repo_lock_owner))" >&2
          exit 75
        fi
        echo "$(date '+%F %T') repo busy (held by $(_repo_lock_owner)); skipping this run"
        exit 0
      fi
      echo "$(date '+%F %T') gave up after ${wait_max}s waiting for the repo lock held by $(_repo_lock_owner)" >&2
      exit 75
    fi
    sleep 5
    waited=$(( waited + 5 ))
  done
  rm -f "$skip_file"
  # Remember whether a rebase was already under way, so the exit trap never aborts someone else's.
  if _repo_rebase_in_progress; then REPO_REBASE_BEFORE=1; else REPO_REBASE_BEFORE=0; fi
}
