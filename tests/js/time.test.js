// Tests for the next-game card's day logic in docs/core.js. The answers depend
// on the viewer's time zone, so CI runs this file under several values of TZ:
//   for tz in America/Edmonton America/Vancouver Europe/London Asia/Tokyo America/New_York; do
//       TZ=$tz node --test tests/js/*.test.js
//   done
const test = require("node:test");
const assert = require("node:assert/strict");
const { localGameDay, isOtherDay, whenText, countdownParts, fmtDay } = require("../../docs/core.js");

test("countdownParts", () => {
  const start = "2026-12-09T02:00:00Z";
  const at = Date.UTC(2026, 11, 9, 2);
  const before = (d, h, m, s) => at - ((((d * 24 + h) * 60 + m) * 60 + s) * 1000);
  assert.deepEqual(countdownParts(start, before(2, 3, 4, 5)), { d: 2, h: 3, m: 4, s: 5 });
  assert.deepEqual(countdownParts(start, before(1, 0, 0, 0)), { d: 1, h: 0, m: 0, s: 0 });
  assert.deepEqual(countdownParts(start, before(0, 0, 59, 59)), { d: 0, h: 0, m: 59, s: 59 });
  assert.deepEqual(countdownParts(start, at - 1), { d: 0, h: 0, m: 0, s: 1 }, "part seconds round up");
  assert.equal(countdownParts(start, at), null, "exactly at the start");
  assert.equal(countdownParts(start, at + 1000), null, "past");
  for (const bad of ["2026-12-09", "TBD", "2026-12-09Tnonsense", "", null, undefined]) {
    assert.equal(countdownParts(bad, 0), null, String(bad));
  }
});

const TZ = process.env.TZ;

// [year, month (1-12), day] of a Date in local time.
const ymd = d => [d.getFullYear(), d.getMonth() + 1, d.getDate()];

// The evening of 8 December where it's played (Edmonton), but already
// 9 December in Europe and Asia.
const GAME = { date: "2026-12-08", start: "2026-12-09T02:00:00Z" };
const NOW = new Date(2026, 11, 8, 9); // 8 December, 09:00 local

// Expected answers per viewer zone. With TZ unset (a local run) or set to a
// zone not listed, work the answer out from the machine's own zone.
const EXPECTED = {
  "America/Vancouver": { day: 8, when: "Today", yourTime: false },
  "America/Edmonton": { day: 8, when: "Today", yourTime: false },
  "Europe/London": { day: 9, when: "Tomorrow", yourTime: true },
  "Asia/Tokyo": { day: 9, when: "Tomorrow", yourTime: true },
};
function expected() {
  if (EXPECTED[TZ]) return EXPECTED[TZ];
  const day = new Date(GAME.start).getDate();
  return day === 8
    ? { day, when: "Today", yourTime: false }
    : { day, when: "Tomorrow", yourTime: true };
}

test(`game day follows puck drop in the viewer's zone (TZ=${TZ ?? "unset"})`, () => {
  const exp = expected();
  const d = localGameDay(GAME);
  assert.deepEqual(ymd(d), [2026, 12, exp.day]);
  assert.equal(d.getHours(), 12);
  assert.equal(whenText(GAME, NOW), exp.when);
  assert.equal(isOtherDay(GAME), exp.yourTime);
});

test("falls back to game.date without a usable start", () => {
  for (const start of [undefined, "", "TBD", "2026-12-09Tnonsense", "2026-12-08"]) {
    const game = { date: "2026-12-08", ...(start === undefined ? {} : { start }) };
    const d = localGameDay(game);
    assert.deepEqual(ymd(d), [2026, 12, 8], `start = ${JSON.stringify(start)}`);
    assert.equal(d.getHours(), 12);
    assert.equal(isOtherDay(game), false);
    assert.equal(whenText(game, NOW), "Today");
  }
});

test("whenText counts whole days and keeps past days at Today", () => {
  const game = { date: "2026-12-11" };
  assert.equal(whenText(game, new Date(2026, 11, 8, 0, 5)), "In 3 days");
  assert.equal(whenText(game, new Date(2026, 11, 10, 23, 55)), "Tomorrow");
  assert.equal(whenText(game, new Date(2026, 11, 11, 23, 55)), "Today");
  assert.equal(whenText(game, new Date(2026, 11, 12, 9)), "Today");
});

// Days in `year` whose local noon has a different UTC offset from the
// previous day's: the clock changes in the zone the tests run in.
// Assumes each change happens at night and lasts until at least the next
// change, which holds for every current daylight-saving rule. It compares
// noons, so a change that was undone within the same day would be missed.
function clockChanges(year) {
  const days = [];
  for (let day = 2; ; day++) {
    const d = new Date(year, 0, day, 12); // day 32 is 1 February, and so on
    if (d.getFullYear() !== year) break;
    const prev = new Date(year, 0, day - 1, 12);
    if (d.getTimezoneOffset() !== prev.getTimezoneOffset()) {
      days.push([d.getFullYear(), d.getMonth() + 1, d.getDate()]);
    }
  }
  return days;
}

const DST_DAYS = clockChanges(2027);
test(`clock changes don't shift the day count (TZ=${TZ ?? "unset"})`,
  { skip: DST_DAYS.length === 0 && `no clock changes in ${TZ ?? "unset"} in 2027` },
  () => {
    // CI runs London, which still changes its clocks, so at least one run
    // exercises this test. Checking the dates (not just the count) shows
    // which days the helper found if London's rules ever change.
    if (TZ === "Europe/London") {
      assert.deepEqual(DST_DAYS, [[2027, 3, 28], [2027, 10, 31]]);
    }
    for (const [y, m, d] of DST_DAYS) {
      for (const offset of [-1, 1]) { // the day before and the day after
        for (const hour of [0, 9, 23]) {
          const now = new Date(y, m - 1, d + offset, hour, 30);
          const kickoff = new Date(y, m - 1, d + offset + 2, 19);
          const iso = [kickoff.getFullYear(), kickoff.getMonth() + 1, kickoff.getDate()]
            .map(n => String(n).padStart(2, "0")).join("-");
          const game = { date: iso, start: kickoff.toISOString() };
          assert.equal(whenText(game, now), "In 2 days", `now = ${now}`);
        }
      }
    }
  });

test("fmtDay formats a Date with the card's options", () => {
  const opts = { weekday: "short", month: "short", day: "numeric" };
  assert.equal(fmtDay(new Date(2026, 11, 9, 12), opts, "en-CA"), "Wed, Dec 9");
  // The cache is keyed by locale as well as options.
  assert.equal(fmtDay(new Date(2026, 11, 9, 12), opts, "en-GB"), "Wed 9 Dec");
  assert.equal(fmtDay(new Date(2026, 11, 9, 12), opts, "en-CA"), "Wed, Dec 9");
});
