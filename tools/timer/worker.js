// dashboards-timer: a Cloudflare Worker that starts GitHub Actions workflows on time.
// GitHub's own `schedule:` trigger started no run of iss.yml or donki.yml for 9.5 hours on
// 3-4 Dec 2026, so the workflows are started from here with workflow_dispatch instead.
//
// One Cron Trigger fires every 5 minutes (the free plan allows 5 per account). On each tick the
// Worker works out which entries in SCHEDULE are due and asks GitHub to run them.
//
// Secret: GH_TOKEN, a fine-grained GitHub token limited to the repos below with
// "Actions: Read and write" only. Set it with `npx wrangler secret put GH_TOKEN`; it is never logged.
//
// LOG RULE: log lines carry only workflow names, times and HTTP status codes. Never the token,
// never a response body, never anything personal.

// `minutes`: minutes past the hour (must be multiples of 5, the tick). `hours`: "*" or a list.
// `tz`: the clock the hours and minutes are read in ("UTC" or "Europe/London").
export const SCHEDULE = [
  { repo: "Baskers1/dashboards", workflow: "iss.yml", tz: "UTC", hours: "*", minutes: [0, 10, 20, 30, 40, 50] },
  { repo: "Baskers1/dashboards", workflow: "donki.yml", tz: "UTC", hours: [0, 3, 6, 9, 12, 15, 18, 21], minutes: [15] },
  // Night-sky data: 12:05 London builds the new night's computed part, then hourly through the night.
  { repo: "Baskers1/dashboards", workflow: "sky-data.yml", tz: "Europe/London",
    hours: [12, 17, 18, 19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5, 6, 7, 8], minutes: [5] },
  // Trial of the no-AI weather build (publishes nothing): 08:55 to 18:55 London, after the hourly Claude tasks.
  { repo: "Baskers1/dashboards", workflow: "weather-trial.yml", tz: "Europe/London",
    hours: [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18], minutes: [55] },
];

// The clock time of `date` in `tz`, rounded to the nearest 5-minute tick (a cron event can be a
// few seconds late).
export function tick(date, tz) {
  const t = new Date(Math.round(date.getTime() / 300000) * 300000);
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .formatToParts(t);
  const get = (k) => Number(parts.find((p) => p.type === k).value);
  return { hour: get("hour"), minute: get("minute") };
}

export function due(schedule, date) {
  return schedule.filter((e) => {
    const { hour, minute } = tick(date, e.tz);
    return (e.hours === "*" || e.hours.includes(hour)) && e.minutes.includes(minute);
  });
}

export async function dispatch(entry, token, fetchImpl = fetch) {
  const url = `https://api.github.com/repos/${entry.repo}/actions/workflows/${entry.workflow}/dispatches`;
  const r = await fetchImpl(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "dashboards-timer",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  return r.status; // 204 means GitHub accepted it
}

export async function run(date, env, fetchImpl = fetch, schedule = SCHEDULE) {
  if (!env.GH_TOKEN) throw new Error("GH_TOKEN secret is not set");
  const results = [];
  for (const e of due(schedule, date)) {
    let status;
    try {
      status = await dispatch(e, env.GH_TOKEN, fetchImpl);
    } catch (err) {
      status = "network-error";
    }
    results.push(`${e.repo.split("/")[1]}/${e.workflow} ${status}`);
  }
  console.log(`${date.toISOString()} ${results.length ? results.join(", ") : "nothing due"}`);
  const failed = results.filter((r) => !r.endsWith(" 204"));
  if (failed.length) throw new Error(`dispatch failed: ${failed.join(", ")}`); // shows as a failed run in Cloudflare
  return results;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(run(new Date(event.scheduledTime), env));
  },
  // No public page: anything that reaches the Worker over HTTP gets a bare 404.
  async fetch() {
    return new Response("Not found", { status: 404 });
  },
};
