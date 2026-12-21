// Self-test for tools/timer/worker.js (no network): node tools/timer/test_worker.mjs
import assert from "node:assert/strict";
import { SCHEDULE, tick, due, run } from "./worker.js";

const at = (s) => new Date(s);
const names = (d) => due(SCHEDULE, at(d)).map((e) => e.workflow);

// ISS every 10 minutes, DONKI at :15 every 3 hours (UTC).
assert.deepEqual(names("2026-12-04T10:00:00Z"), ["iss.yml"]);
assert.deepEqual(names("2026-12-04T10:05:00Z"), []);
assert.deepEqual(names("2026-12-04T09:15:00Z"), ["donki.yml"]);
assert.deepEqual(names("2026-12-04T10:15:00Z"), []);
// Sky data at :05 London time: 12:05, then hourly 17:05 to 08:05. Not in the day.
assert.deepEqual(names("2026-12-04T12:05:00Z"), ["sky-data.yml"]);
assert.deepEqual(names("2026-12-04T17:05:00Z"), ["sky-data.yml"]);
assert.deepEqual(names("2026-12-05T03:05:00Z"), ["sky-data.yml"]);
assert.deepEqual(names("2026-12-05T08:05:00Z"), ["sky-data.yml"]);
assert.deepEqual(names("2026-12-05T09:05:00Z"), []);
assert.deepEqual(names("2026-12-04T15:05:00Z"), []);
assert.deepEqual(names("2026-07-01T11:05:00Z"), ["sky-data.yml"]); // 12:05 BST
// Weather trial at :55 London time, 08:55 to 18:55.
assert.deepEqual(names("2026-12-04T08:55:00Z"), ["weather-trial.yml"]);
assert.deepEqual(names("2026-12-04T18:55:00Z"), ["weather-trial.yml"]);
assert.deepEqual(names("2026-12-04T19:55:00Z"), []);
assert.deepEqual(names("2026-07-01T07:55:00Z"), ["weather-trial.yml"]); // 08:55 BST
// A tick that arrives a few seconds late still counts.
assert.deepEqual(names("2026-12-04T10:00:07Z"), ["iss.yml"]);
assert.deepEqual(names("2026-12-04T09:59:56Z"), ["iss.yml"]);

// Europe/London entries follow the clock change: 06:25 London is 06:25Z in winter, 05:25Z in summer.
const london = [{ repo: "a/b", workflow: "x.yml", tz: "Europe/London", hours: [6], minutes: [25] }];
assert.equal(due(london, at("2026-12-04T06:25:00Z")).length, 1);
assert.equal(due(london, at("2026-07-01T05:25:00Z")).length, 1);
assert.equal(due(london, at("2026-07-01T06:25:00Z")).length, 0);
assert.deepEqual(tick(at("2026-03-29T01:00:00Z"), "Europe/London"), { hour: 2, minute: 0 }); // BST starts

// Every minute in SCHEDULE must be a 5-minute tick, or it would never fire.
for (const e of SCHEDULE) for (const m of e.minutes) assert.equal(m % 5, 0, `${e.workflow} minute ${m}`);

// run(): sends the right request, logs no token, and throws when GitHub refuses.
const calls = [], logs = [];
const origLog = console.log; console.log = (s) => logs.push(s);
const ok = async (url, init) => { calls.push({ url, init }); return { status: 204 }; };
const res = await run(at("2026-12-04T09:00:00Z"), { GH_TOKEN: "test-token-abc" }, ok);
assert.deepEqual(res, ["dashboards/iss.yml 204"]);
assert.equal(calls[0].url, "https://api.github.com/repos/Baskers1/dashboards/actions/workflows/iss.yml/dispatches");
assert.equal(calls[0].init.method, "POST");
assert.equal(JSON.parse(calls[0].init.body).ref, "main");
assert.ok(!logs.join("\n").includes("test-token-abc"), "token must never be logged");
await assert.rejects(run(at("2026-12-04T09:00:00Z"), { GH_TOKEN: "t" }, async () => ({ status: 403 })), /dispatch failed: dashboards\/iss.yml 403/);
await assert.rejects(run(at("2026-12-04T09:00:00Z"), {}, ok), /GH_TOKEN secret is not set/);
console.log = origLog;
console.log("test_worker.mjs: all passed");
