#!/usr/bin/env bash
# Commit the named files and push them to main from a GitHub Actions run.
# Usage: tools/gha_commit.sh "<commit message>" <file> [<file> ...]
#
# Other writers push to main too (the other workflows, the iMac's hourly sync, Claude's
# publishing tasks). Each writer touches its own files, so a rebase never conflicts; a push
# that loses the race is rebased and retried, three times at most, then the run fails loudly.
set -euo pipefail
msg=$1; shift
git add -- "$@"
if git diff --cached --quiet; then echo "no change"; exit 0; fi
git -c user.name="Baskers1" -c user.email="80006080+Baskers1@users.noreply.github.com" \
    commit -q -m "$msg" -- "$@"
for attempt in 1 2 3; do
  if git push -q origin HEAD:main; then echo "pushed $(git rev-parse --short HEAD)"; exit 0; fi
  echo "push attempt $attempt lost the race; rebasing on origin/main" >&2
  git pull -q --rebase origin main
done
echo "::error::could not push after 3 attempts" >&2
exit 1
