// Tests for the next-game card's day logic in docs/core.js. The answers depend
// on the viewer's time zone, so CI runs this file under several values of TZ:
//   for tz in America/Edmonton America/Vancouver Europe/London Asia/Tokyo; do
//       TZ=$tz node --test tests/js/*.test.js
//   done
const test = require("node:test");
const assert = require("node:assert/strict");
const { localGameDay, isOtherDay, whenText, fmtDay } = require("../../docs/core.js");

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

// Edmonton's 2027 clock changes. Only meaningful in Edmonton time.
// Note: the tz database shipped with Node 26 (2026e) has Alberta stay on
// UTC-6 after March 2026, so there these dates have no clock change.
const DST_DAYS = [[2027, 3, 14], [2027, 11, 7]];
test("DST changes don't shift the day count (Edmonton)",
  { skip: TZ !== "America/Edmonton" && "only meaningful with TZ=America/Edmonton" },
  () => {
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
