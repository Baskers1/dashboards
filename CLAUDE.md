# dashboards

Static dashboards published via GitHub Pages. Data files under `data/` are
refreshed by scheduled GitHub Actions workflows and jobs on the owner's iMac, committed, and pushed; the
Pages build then republishes the site.

## Debugging rule: no fix without an observed failure

Before proposing a remedy, name the failure you are explaining and quote the
output that shows it. If there is no such output, say "this has not failed
yet" and stop.

This rule exists because of a real detour on 2026-11-01. `bash
tools/iss-update.sh` failed with `No such file or directory`. The cause was a
stale checkout: the file was committed at `cbfde37` on `origin/main`, and the
Mac was still on `d524b4c`, so `git pull` was the whole fix. Instead the
session volunteered that launchd could not reach a locked macOS keychain,
walked the user through nine steps of SSH key setup, illustrated the theory
with an invented `Device not configured` error it had never observed, and then
asserted the keychain was "the actual bug". `~/bin/sync-dashboards.sh`
disproved it: that job pushes over HTTPS with `credential.helper=osxkeychain`
under launchd every hour and had five clean runs that same day.

Three habits to keep:

- Distinguish "this could fail because X" from "this failed because X". Never
  let the first borrow the second's grammar.
- Never write a sample error message in a way that reads as observed. If it is
  constructed, label it as constructed, or omit it.
- `No such file or directory` on a tracked file means check the checkout
  (`git log --oneline -1 HEAD` vs `origin/main`) before anything else. A fetch
  updates remote refs only; it never touches the working tree.

## Scheduled jobs on GitHub Actions (moved from the iMac, 3 Dec 2026)

**Back on Actions, timer only (4 Dec 2026).** After the move, GitHub's own `schedule:` started no
run of `iss.yml` or `donki.yml` between 23:14 on 3 Dec and 08:55 on 4 Dec, so the Space Weather data
went 9½ hours stale (in late October the 3-hourly DONKI schedule had also run only every 4 to 8 hours).
The iMac's `com.dashboards.iss` and `com.dashboards.donki` agents were restored at 08:56 as a stopgap.
Once the Cloudflare timer below was deployed, both workflows went back to Actions with no `schedule:`
of their own: the timer starts them with `workflow_dispatch`. Checked 15:05 on 4 Dec: neither agent is
in `launchctl list` or `~/Library/LaunchAgents`, and the timer had started `iss.yml` every 10 minutes
all afternoon. So there is one writer per file again. Do not reload the iMac agents, and do not add a
`schedule:` back to these workflows, or two writers will fight over `data/orbit.json`.

### The Cloudflare timer (`tools/timer/`)

Because GitHub's own `schedule:` cannot be relied on, a Cloudflare Worker, `dashboards-timer`, starts
the workflows with `workflow_dispatch`. One Cron Trigger fires every 5 minutes (the free plan allows 5
per account); `SCHEDULE` in `tools/timer/worker.js` says which workflow is due on which tick, in UTC or
Europe/London time. To add a job: add a `SCHEDULE` row, run `node tools/timer/test_worker.mjs`, and
redeploy with `cd tools/timer && npx wrangler deploy`. Its only secret is `GH_TOKEN`: a fine-grained
token for `dashboards` and `dashboards-data` with "Actions: Read and write" and nothing else
(`npx wrangler secret put GH_TOKEN`). The Worker logs only workflow names and HTTP status codes; a
refused dispatch makes the Cloudflare run fail, so it shows in the Worker's dashboard.

| Workflow | Runs | Writes | Notes |
|---|---|---|---|
| `.github/workflows/iss.yml` | every 10 min at :00, :10 … UTC (timer only) | `data/orbit.json`, `data/kp.json`, `data/aurora.json` | was `com.dashboards.iss`; Kp/AuroraWatch still fetched at most every 30 min |
| `.github/workflows/donki.yml` | every 3 h at :15 UTC (timer only) | `data/donki.json` | was `com.dashboards.donki` |
| `.github/workflows/linkcheck-shadow.yml` | Sundays 06:11 | nothing (report only) | compares a GitHub-side run with the iMac's ledger; the iMac job below still owns the ledger |
| `.github/workflows/sky-data.yml` | 12:05, then hourly 17:05-08:05 Europe/London (timer only) | `data/sky/<town>.json` | `tools/fetch_sky.py`; the 12:05 run starts a new night |
| `.github/workflows/weather-trial.yml` | hourly 08:55-18:55 Europe/London (timer only) | `<area>/weather/index.html` and `data.json`, eight areas | no AI: builds from `dashboards-data`, checks each page in Chrome, publishes those that pass with `tools/weather_publish.sh` (see below) |

Each workflow except the weather one pushes through `tools/gha_commit.sh`: it commits only its own files and, if another
writer pushed first, rebases and retries three times (test: `bash tools/test_gha_commit.sh`).
Each workflow has its own concurrency group, so a slow run waits instead of overlapping itself.
GitHub may start a scheduled run some minutes late; that is expected, not a failure.
The iMac's `com.dashboards.iss` and `com.dashboards.donki` agents were unloaded on 3 Dec, restored
for a few hours on 4 Dec, and removed again once the timer took over (see above).

### Weather pages: two writers until the switch is finished

`tools/weather_publish.sh` and the hourly Claude "Mirror" task (:53) both write the eight weather pages.
Both build from the same iMac data, so whichever lands last is right. Because they share files, the script
never rebases: each try starts again from GitHub's latest `main`, up to 5 times. Commits made with a run's own
token start no other workflow, so `checks.yml` does not see them; the script applies the same page rules itself
before it pushes. Its commits read "Weather pages <time>", the Mirror's read "Mirror <time>".
A page whose data is too old is left as it was. Before the claude.ai weather pages become once-a-day copies,
take the eight weather pages out of the Mirror task, or it will put the older copy on this site.
Dry run: Actions, "Weather pages", Run workflow, untick "publish". `bash tools/test_weather_publish.sh` covers
the script and runs in CI.

**Parts that stop updating: `tools/weather_stale.py`.** A part that cannot be refreshed keeps its last good copy and
the run stays green. Tayside's storm overflow list sat at 21 Dec 17:37 for three days that way. So after each build the
`stale` job reads the published `data.json` files and, if any part is over 24 hours old (or a tide table ends today),
opens one GitHub issue, "Weather pages: some information has stopped updating", assigned to Sarah. It comments when
another part joins and closes itself on recovery. The limit is 24 hours because nothing is collected overnight. It does
not see single river gauges or air stations that go quiet, or the timer itself stopping. Test: `python3
tools/test_weather_stale.py` (in CI).

## Scheduled jobs on the iMac (`baskersimac@iMac`)

These still run on the iMac: the NPT social pull (its cache holds people's posts and usernames,
which must not sit in a public repo's Actions cache) and the weekly link check (until the
report-only run shows GitHub's results match). They are launchd agents in `~/Library/LaunchAgents`,
run only while the user is logged in, and hardcode
`/Users/baskersimac/.pyenv/versions/3.13.15/bin/python3` because launchd
supplies a bare `PATH`. A pyenv upgrade silently breaks them all.

| Job | Script | Interval | Repo | Logs |
|---|---|---|---|---|
| `com.dashboards.nptsocial` | `tools/npt-social-update.sh` (in this repo; runs `tools/fetch_npt_social.py`) | daily 06:23 | `~/dashboards`, HTTPS + keychain | `/tmp/dashboards-nptsocial.{log,err}` |
| `com.dashboards.linkcheck` | `tools/linkcheck-update.sh` (in this repo; runs `tools/check_links.py`, ~20 min incl. lychee) | weekly, Sun 05:41 | `~/dashboards`, HTTPS + keychain | `/tmp/dashboards-linkcheck.{log,err}`, report `~/.cache/linkcheck/report-<date>.md` |
| hourly sync | `~/bin/sync-dashboards.sh` (not in this repo) | hourly at :10 | `~/dashboards-source`, HTTPS + keychain | `~/dashboards-source/.last-sync-status.txt` |

### One job at a time: `tools/repo-lock.sh`

The jobs that write in `~/dashboards` share one working tree, so each takes a lock straight after its `cd`
(`. tools/repo-lock.sh; repo_lock 2700`, or `repo_lock 120 skip` for ISS). Since 22 Dec 2026 there are three: NPT
social, the link check, and the sky refresh, which takes it inside `tools/sky_publish.sh` and waits up to 20
minutes (ISS and DONKI ran here until 4 Dec). Observed failure that
caused it, 2 Dec 2026: the ISS job committed at 06:23:06 while `com.dashboards.nptsocial` was mid-pull,
and the pull died with exit 128, `/tmp/dashboards-nptsocial.err` reading "warning: fetch updated the
current branch head ... error: Your local changes to the following files would be overwritten by
merge: data/orbit.json ... fatal: Cannot fast-forward your working tree." `--autostash` cannot help:
git tries that fast-forward before the rebase step that autostash covers.

- The lock is `.git/dashboards-job.lock`, taken with macOS `/usr/bin/shlock` and holding the owner's
  pid. A lock whose process has died is taken over on the next attempt; a live job is never robbed,
  however slow. Remove it by hand with `rm -f ~/dashboards/.git/dashboards-job.lock`.
- Any job that exits non-zero, or ISS skipping 6 runs in a row, appends to
  `~/Library/Logs/dashboards-job-failures.log` and raises a macOS notification.
- `bash tools/test_repo_lock.sh` checks it (macOS only, since it needs `shlock`; not in CI).
- A Claude session or a person running git in `~/dashboards` by hand does not take the lock.

Credentials: the keychain works fine under launchd — do not "fix" it. `com.dashboards.nptsocial` is
the one job that needs more than the keychain, because ScrapeCreators is a paid API: it reads
`SCRAPECREATORS_API_KEY` from `~/.config/npt-social/env`, which is outside the repo and outside the
plist so it cannot be committed by accident. If that file is missing the job exits 1 and logs why. This
repo's remote is HTTPS with the keychain, like `~/dashboards-source`, and `commit.gpgsign` is `false` in
its `.git/config`. Keep both. From 2026-11-01 to 2026-12-22 the remote was SSH with a key held in
1Password; on 22 Dec that failed in the scheduled jobs with "communication with agent failed", and a
signed commit failed too (see the lost race below).

`~/dashboards-source` is a separate repository from this one. Something other
than `sync-dashboards.sh` also commits to it (commits titled `Hourly sync
<timestamp>`, whereas the script writes `sync: <timestamp>`) — most likely a
GitHub Action. Unverified.

## Why sky pages sometimes lose their hardening

Every published page must carry the `Content-Security-Policy` meta and the
`dash-guard` inline script that `tools/harden.py` injects. The builder in
`dashboards-source` does **not** emit them: `sky/work/<town>/dashboard.html` is
unhardened, and `tools/sync.py --harden-only`, run in the publishing repo after
the copy, is what adds them. Copy a built page in and skip that step and the
page is published without its CSP or its DOM sanitiser.

`Sky dashboards morning refresh (Mac)` (`trig_01NTcr39czUs5KcrChm42w6V`, 07:52) and `Sky dashboards
evening refresh (Mac)` (`trig_01575SzYtwaVj7PWhwE2t5bM`, 16:52) build ten towns, then publish them with
one command, `tools/sky_publish.sh morning` or `evening` (since 22 Dec 2026; before that, each prompt
listed the `cp`, harden and git commands itself). The script publishes all ten pages or none. It runs
`--harden-only`, stops if hardening touched any file but the ten pages, and stops if a page lacks its
CSP or `dash-guard`. **Any publish of sky pages, by a task or by hand, goes through this script.** Never
copy the pages in and commit them yourself.

### Why publishing is a script: the lost race of 21 Dec 2026

The 07:56 push on 21 Dec was rejected because another job had pushed first. The task rebased once, as its
prompt allowed, and was rejected again, so it stopped and left its commit in `~/dashboards`. The 16:52
run then failed with "Not possible to fast-forward, aborting". On 22 Dec at 06:24 the NPT job tried to
rebase that commit, signing failed with "1Password: failed to fill whole buffer" (cause unknown), and the
checkout was left mid-rebase, so the 07:52 run failed too. The live pages went from 16:55 on 20 Dec to
09:31 on 22 Dec without a refresh. So the script:

- holds the shared lock for the whole publish. The lock belongs to one process, so commands sent in
  separate shell calls cannot hold it;
- after a failed push, takes its own commit out, gets GitHub's latest and publishes again, five tries at
  most. It never rebases, merges or force-pushes, so it cannot leave a half-finished rebase;
- on any failure, puts the checkout back as it found it;
- refuses to start if the checkout is not on `main`, has edited tracked files or holds unsent commits,
  because those belong to someone else;
- refuses a page that is not dated today or was built more than 90 minutes ago.

Its last line is `RESULT: PUBLISHED ...` or `RESULT: FAILED (...)`. The exception is a lock that stays busy,
which exits 75 with no RESULT line. The tasks run it in the background and log to
`/tmp/sky-publish-morning.log` or `/tmp/sky-publish-evening.log`. A run that does not publish says FAILED in
the email subject. `bash tools/test_sky_publish.sh` covers it and runs in CI. The prompts are copied in
`dashboards-source/task-prompts/`.

### The drift of 1 Nov 2026

The 2026-11-01 drift came from outside the schedule. `d524b4c` (22:26) stripped
the hardening from four pages, and the evidence says no scheduled run made it:

- the morning task's `last_fired_at` was 07:52:29Z, the evening task's
  16:53:03Z; neither fired near 22:26
- it touched four pages (ammanford, carnoustie, dundee, ramsgate), not the six
  both tasks published at the time — exactly the four that existed before plymouth and
  rickmansworth were added that morning at 11:24 and 11:28
- it was a net deletion (49 insertions, 101 deletions), i.e. it replaced
  hardened pages with unhardened builds rather than failing to add anything
- both task prompts were edited at 22:45, nineteen minutes *after* it

So it was an ad-hoc publish that ran part of the task's step 3 by hand, copying
four stale `work/<town>/dashboard.html` files left over from the morning build
and omitting the `--harden-only` line.

That was possible because, at the time, the harden step existed only inside those two task
prompts. Nothing in the repository enforced it, so any ad-hoc publish bypassed it
silently, and `sync-rules` only caught the result once it was already on `main` —
where a red run on a push nobody reads is invisible.

## The pre-commit guard

`tools/githooks/pre-commit` now refuses any commit that stages a published page
`tools/sync.py` would still change. It is tracked, so it travels with the repo,
but git never enables a hook automatically — **install it once per clone**:

    git config core.hooksPath tools/githooks

It checks the *staged* text, not the working tree, since that is what a commit
publishes. `tools/check_hardened.py` does the work by applying
`sync.page_text()` — the same `harden(redact(rewrite_links(t)))` pipeline
`fix_pages` writes with — and refusing anything it would alter. That shared
function is deliberate: a hook that grepped for `dash-guard` would drift from
what `sync.py` actually requires, and would wave through a page that is hardened
but still carries an unrewritten link or an unredacted contact detail.

Two properties worth preserving if it is ever edited:

- It looks for python only once HTML is actually staged, so the launchd jobs that
  commit data files alone (`data/orbit.json`, `data/kp.json`, `data/donki.json`) never reach that
  code and cannot be broken by it.
- It fails closed. No python, or a `git diff` that errors, refuses the commit
  rather than passing; `git commit --no-verify` is the deliberate bypass.

`python3 tools/test_check_hardened.py` covers it and runs in CI.

`tools/githooks/pre-push` lives beside it and guards `main` against force-pushes
and deletions (installed 2026-10-21, originally in `.git/hooks`). Both hooks are
served from the one directory because **`core.hooksPath` replaces `.git/hooks`
wholesale rather than adding to it**: setting it silently disabled this pre-push
hook until it was moved here, since `tools/githooks/` held only `pre-commit`.
Verified, not assumed — with `core.hooksPath` set, a `.git/hooks/pre-push` that
exits 1 does not run and the push succeeds. So any hook this repo relies on must
live in `tools/githooks/`, and before telling anyone to set `core.hooksPath`,
check `ls .git/hooks/ | grep -v '\.sample$'` for hooks that would be switched
off. Fast-forward pushes, including the ISS job's, are unaffected;
`git push --no-verify` is the deliberate bypass.

## A page absent from dashboards.json is never hardened

`sync.py --harden-only` iterates `tools/dashboards.json`, so a page published
without an entry there is outside the harden regime *and* invisible to
`sync-rules`, which only compares what that command would write. `sky/iss/`
was added in `cbfde37` and served live with an inline script, no CSP and no
dash-guard for exactly that reason — the same class of bug as the drift above,
with no red CI to betray it.

It later became a redirect stub to the ISS tab of `space-weather`, and on
3 Nov 2026 the stub and its `local:sky-iss` entry were removed together. When
adding a published page, add its `dashboards.json` entry in the same commit, or
nothing will ever check it; when removing one, delete the page in the same commit.

## The hourly sync, `~/bin/sync-dashboards.sh` (rewritten 7 Dec 2026)

Until 7 Dec 2026 the script wrote `✓ sync complete` before its push, and pushed only
after making a commit of its own. So a clean heartbeat did not prove anything landed,
and commits made by hand on `main` in `~/dashboards-source` were never pushed. That is
what stranded the Venue Watch fixes overnight on 6-7 Dec: GitHub moved on, and every
hourly pull from 01:20 to 09:21 failed with "Not possible to fast-forward", seen by
nobody (incident F6).

Now the script:

- pulls with `--ff-only`, and syncs only when the checkout is on `main`;
- pushes whenever `main` is ahead of `origin/main`, whoever made the commits;
- writes `✓ sync complete` only after the pull, commit and push have all worked;
- on any failure (pull, push, or checkout not on `main`) writes
  `✗ <reason> (ahead A, behind B)` to `.last-sync-status.txt`, appends a
  `com.dashboards.sync:` line to `~/Library/Logs/dashboards-job-failures.log`,
  raises a macOS notification and exits 1.

So a `✓` line now means the push landed. To check by hand anyway:

    cd ~/dashboards-source && git fetch -q origin main && git log --oneline origin/main..HEAD

Empty output means everything is pushed. The script is not in any repo. Its backup from
before the change is `~/bin/sync-dashboards.sh.bak-2026-12-07`, and its test harness is
`bash ~/bin/sync-test/test-sync.sh ~/bin/sync-dashboards.sh` (a throwaway bare repo,
5 cases). Do not point the harness at the backup: the old script ignores `SYNC_DIR` and
would sync the real repo.

## Listing links and data/link-ledger.json

Rules are in `LINKS.md` in dashboards-source. `tools/check_links.py` (weekly, `com.dashboards.linkcheck`)
checks every listing link on the What's On, Menu Watch, Community Watch and Consultation Watch pages and
writes `data/link-ledger.json`: only URLs that are dead or cant_check, with `dead_runs` /
`cant_check_runs`. `sync.py` `drop_dead()` publishes a URL dead on two runs without its link, inside
`page_text()`, so the pre-commit hook and CI agree with it automatically. When the ledger changes,
`sync.py --harden-only` changes pages, so the job commits the ledger and those pages together; a
ledger committed without its pages makes the "publishing rules" CI step go red.

`tools/check_hardened.py` also refuses a staged page whose data holds a link value with template code
(double curly braces, or a dollar sign followed by a brace) or a JS null (`=undefined`, `NaN`...).
Do not type those brace pairs literally in any `.md` file here: GitHub Pages runs Markdown through
Jekyll's Liquid, and an unclosed double brace failed the Pages build on 18 Nov 2026.

## Generated data files

`data/sky/<town>.json` (one per sky page, about 10 KB) is written by `tools/fetch_sky.py` from
`sky-data.yml`. Four parts, each with its own `...At` time, and a part that cannot be refreshed keeps its
previous copy: `daily` (computed with Skyfield + DE421, no network: twilight bands, dark window = darkest
twilight band minus Moon-up time, Moon card, planets, meteor showers, ISS and Tiangong passes from `data/orbit.json`, and `tiangongMaxEl`, the highest Tiangong can
ever get from that town: its orbit is tilted 41.5°, so from Dundee, Carnoustie, Leeds and Harrogate it never reaches the 10° a
pass needs),
`weather` (Open-Meteo hourly cloud by layer, visibility, dew point; fog and dew flags), `seeing` (7Timer!,
indicative, refetched every 3 hours) and `space` (copied from `data/kp.json`). The "night" is the London
date of the evening and rolls over at 12:00 London time. `stale` lists parts the page should flag. Towns
and the yearly meteor list are in `tools/sky_static.json`; the meteor list must be extended each December
from the next IMO calendar (the run warns from 30 days before it ends). Rise and set times use Skyfield's
`find_risings` / `find_settings` (top limb), which matched USNO to the minute; the older
`risings_and_settings` was 1.5 minutes out for the Moon. `python3 tools/test_fetch_sky.py` checks it.

### No private text in logs: `tools/log_guard.py`

Sarah's rule: no log may ever print anything private. Any new scheduled step that can print fetched
text runs as `python3 tools/log_guard.py -- <command>`. The guard captures all output and, if any line
looks like an email, phone number, key, token, password or a GitHub-masked secret, prints none of it
(only line numbers and pattern names) and fails the run with exit 3. `fetch_sky.py` also refuses to write
a data file that matches. `python3 tools/test_log_guard.py` covers it.

`data/kp.json` holds NOAA planetary Kp (last 30 days, plus the 3-day forecast) and the AuroraWatch UK
status, written by `tools/fetch_kp.py` from the ISS job. Each source fails soft, keeping its previous
part of the file. The page treats the file as optional: missing or malformed, it renders without
"tonight" and the Kp labels.

`data/aurora.json` (about 0.5 KB) holds the aurora chance for each town in `tools/sky_static.json`, written by
`tools/fetch_aurora.py` from the ISS job every 10 minutes. The source is NOAA SWPC's OVATION grid
(`ovation_aurora_latest.json`, about 0.9 MB, one-degree cells of `[lon 0-359, lat, chance %]`), whose value is
the chance of aurora **directly overhead** that cell, 30 to 90 minutes ahead. From the UK the aurora is
usually seen low in the north from far south of any cell with a chance, so each town gets `overhead` (its own
cell) and `north` (the highest cell at or north of the town within `rangeKm`, 1,000 km: NOAA says a bright
aurora can be seen from as far as that). It is a nowcast for the next hour, not a forecast for tonight; that
is the Kp forecast in `data/kp.json`. On any failure the previous file is left untouched, so a page must
check `forecastFor` before showing it. `python3 tools/test_fetch_aurora.py` covers it and runs in CI.
Checked 6 Dec 2026 against the live file: the nearest cell with any chance was at 65°N, about 950 km from
Dundee but at a longitude with 0%, so every town read 0/0 on a quiet morning.

`data/sky/lightpollution.json` (under 1 KB) holds each sky town's light pollution from lightpollutionmap.info's
World Atlas 2015 layer (`wa_2015`, Falchi et al. 2016): the artificial sky brightness in mcd/m2, its ratio to the natural
sky, the total in mag/arcsec2 (the SQM unit; bigger is darker) and an approximate Bortle class worked out from that.
`tools/fetch_lightpollution.py` writes it, run by hand only from `.github/workflows/lightpollution.yml` (the atlas does
not change; re-run after adding a town). The key is the repository secret `LPM_API_KEY`, granted by Jurij Stare on
4 Dec 2026 for this cached, credited use; the script never prints it. Credit on the page: "Jurij Stare,
www.lightpollutionmap.info". All towns or nothing: a failed run keeps the previous file.
`python3 tools/test_fetch_lightpollution.py` covers it and runs in CI.

`data/orbit.json` feeds the ISS tab: the ISS orbit data (TLE, from CelesTrak, refetched every 6 hours), the
ground track from 45 minutes ago to 100 minutes ahead, visible passes for each place in `tools/places.json`
over the next 10 days, and the crew (corquaid's community-kept list, every 12 hours). It also keeps Tiangong's
orbit data (`tleTiangong`, CelesTrak NORAD 48274, every 6 hours) for `fetch_sky.py`; a Tiangong failure never stops the ISS. `tools/fetch_orbit.py`
works these out on the iMac with SGP4; each source keeps its previous copy if a fetch fails, and it refuses
to write only when there is no orbit data at all. `tools/places.json` must match `PLACES` in
`sky/space-weather/index.html` (`tools/test_fetch_orbit.py` checks).

Open Notify (the old ISS source, `tools/fetch_iss.py`, retired 3 Nov 2026) was serving a crew list from
2024 and a position about 3,000 km out: checked against wheretheiss.at, which agreed with SGP4 to 0.1°.
`sky/iss/` now only forwards to `sky/space-weather/#iss`.

`data/npt-food-social.json` holds the Neath Port Talbot food-and-drink social pull — forward-dated
venue-night listings, recurring weekly fixtures, venues ranked by independent mentions, permanently
closed venues, and the Facebook feeds worth polling — written by `tools/fetch_npt_social.py` from the
ScrapeCreators API (`SCRAPECREATORS_API_KEY`, never printed). `com.dashboards.nptsocial` runs it
daily; by hand it is:

    python3 tools/fetch_npt_social.py          # throttled: skips if the file is under 20 hours old
    python3 tools/fetch_npt_social.py --force  # ignore the throttle

The agent is a one-off install per machine, since this repo cannot enable a launchd job for you:

    cp tools/launchd/com.dashboards.nptsocial.plist ~/Library/LaunchAgents/
    launchctl load ~/Library/LaunchAgents/com.dashboards.nptsocial.plist

Three things about it are load-bearing:

- **A cold run costs about 560 API credits** (paging stops at Facebook posts over 14 days old), so every response is cached and the fetcher is
  throttled. A re-run against a warm cache is free, which is what makes changing the parsers cheap —
  iterate against the cache, not the API.
- **The cache holds the raw corpus** (posts, usernames, comment text) and defaults to
  `~/.cache/npt-social`, deliberately outside this repo, since anything here is republished on the
  open web. Only the aggregated output is committed: business listings and mention counts, no
  commenter text, and it is passed through `sync.redact()` on the way out. Keep that split.
- **Redaction is not allowed to fail quietly.** The fetcher imports `redact` from `tools/sync.py`
  and exits non-zero if it cannot, rather than writing a file that was never scrubbed. It runs
  unattended, so a silent fallback would publish contact details with nothing going red.
- **The exclusion lists in it are findings, not boilerplate.** "Neath" collides with *beneath* and
  with Fallen London's underground Neath; "Seven Sisters" pulls the Sussex cliffs; "Margam" returns a
  Dubai neighbourhood; "Neath the Wreath" is a gift market in Plano, Texas; and venue names that are
  ordinary phrases ("The Place", "Base", "Miners") inflate the ranking from text like *"this is the
  place to go"*. Each one reached a real pull before it was excluded. Rewriting the filters from
  scratch brings all of them back silently, because nothing downstream fails — the output just gets
  quietly wrong. `python3 tools/test_fetch_npt_social.py` covers them and runs in CI.

The prose brief under `npt-social/` is a write-up over this data, not a scheduled artefact, so the
fetcher does not produce it.
