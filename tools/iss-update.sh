#!/usr/bin/env bash
# Run by launchd (com.dashboards.iss) every 10 minutes: save the ISS orbit, track and passes (and, every half hour,
# Kp and AuroraWatch) for the Space Weather page, and push them.
# Like sync-dashboards.sh it carries no credential: git uses the macOS keychain.
# 10 minutes, not 5: GitHub Pages soft-limits builds to about 10 an hour.
set -euo pipefail

cd "$HOME/dashboards"
# One job at a time in this repo (see tools/repo-lock.sh; NPT social pull collided with ISS, 2 Dec 2026)
. "$HOME/dashboards/tools/repo-lock.sh"
repo_lock 120 skip    # every 10 minutes: if another job has the repo, skip this run
PY_BIN=/Users/baskersimac/.pyenv/versions/3.13.15/bin/python3  # launchd has a bare PATH

git pull -q --rebase --autostash origin main
"$PY_BIN" -I tools/fetch_orbit.py  # ISS track, visible passes per place, crew (needs sgp4 in this python)
# Kp and AuroraWatch for the Space Weather page; fetches at most every 30 minutes, and a failure must not stop the ISS push
"$PY_BIN" -I tools/fetch_kp.py || echo "fetch_kp failed; keeping the previous data/kp.json" >&2
git add data/orbit.json data/kp.json
if git diff --cached --quiet; then echo "nothing to commit"; exit 0; fi
git commit -q -m "ISS position $(date -u '+%Y-%m-%d %H:%M')" -- data/orbit.json data/kp.json
git push -q origin main || { git pull -q --rebase --autostash origin main && git push -q origin main; }
echo "$(date '+%F %T') pushed $(git rev-parse --short HEAD)"
