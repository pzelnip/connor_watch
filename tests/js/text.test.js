// Tests for the game text builders in docs/core.js. Dates are passed in
// already formatted, so these don't depend on locale or time zone.
const test = require("node:test");
const assert = require("node:assert/strict");
const { resultText, optionText, tooltipLine, visitDelta, seasonRankText } = require("../../docs/core.js");

// Games in the shape the page has after enrichGames().
const base = { game_num: 12, home_game: false, opponent_abbrev: "VAN" };
const played = { ...base, completed: true, played: true, goals: 1, assists: 1, total_points_to_date: 30 };
const tentative = { ...played, tentative: true };
const missed = { ...base, completed: true, played: false, goals: 0, assists: 0, total_points_to_date: 28 };
const upcoming = { ...base, home_game: true, completed: false, played: false, goals: null, assists: null, total_points_to_date: null };

test("resultText", () => {
  assert.equal(resultText(played), "2 points");
  assert.equal(resultText({ ...played, goals: 0, assists: 1 }), "1 point");
  assert.equal(resultText(tentative), "2 points, provisional");
  assert.equal(resultText(missed), "did not play");
  assert.equal(resultText(upcoming), "upcoming");
});

test("optionText", () => {
  assert.equal(optionText(played, "Nov 3"), "Game 12 · Nov 3 @ VAN · 2 pts");
  assert.equal(optionText(tentative, "Nov 3"), "Game 12 · Nov 3 @ VAN · 2 pts (provisional)");
  assert.equal(optionText(missed, "Nov 3"), "Game 12 · Nov 3 @ VAN · DNP");
  assert.equal(optionText(upcoming, "Nov 3"), "Game 12 · Nov 3 vs VAN · upcoming");
});

test("tooltipLine", () => {
  assert.equal(tooltipLine(played, "Nov 3"), "Game 12 · Nov 3 @ VAN · 1G 1A · 30 pts");
  assert.equal(tooltipLine(tentative, "Nov 3"), "Game 12 · Nov 3 @ VAN · 1G 1A · 30 pts · provisional");
  assert.equal(tooltipLine(missed, "Nov 3"), "Game 12 · Nov 3 @ VAN · DNP · 28 pts");
  assert.equal(tooltipLine(upcoming, "Nov 3"), "Game 12 · Nov 3 vs VAN · upcoming");
});

test("a tentative flag on a missed game is ignored", () => {
  // Only box-score games are tentative, and those are played; don't call a
  // missed game provisional if the flag ever turns up on one.
  const odd = { ...missed, tentative: true };
  assert.equal(resultText(odd), "did not play");
  assert.equal(optionText(odd, "Nov 3"), "Game 12 · Nov 3 @ VAN · DNP");
  assert.equal(tooltipLine(odd, "Nov 3"), "Game 12 · Nov 3 @ VAN · DNP · 28 pts");
});

// ---- seasonRankText: the line under the hero dial ----

// The history table's totals, in its order.
const HISTORY_PTS = [215, 212, 208, 205, 199, 196, 183, 168, 168, 164, 163, 161, 160, 155, 152, 153];

test("seasonRankText", () => {
  const cases = [
    [216, "Would be a new NHL record", "Finished with a new NHL record"],
    [215, "Would tie Gretzky's NHL record", "Finished level with Gretzky's NHL record"],
    [213, "Would be the 2nd-best season in NHL history", "Finished as the 2nd-best season in NHL history"],
    [210, "Would be the 3rd-best season in NHL history", "Finished as the 3rd-best season in NHL history"],
    [183, "Would tie for the 7th-best season in NHL history", "Finished tied for the 7th-best season in NHL history"],
    [177, "Would be the 8th-best season in NHL history", "Finished as the 8th-best season in NHL history"],
    [163, "Would tie for the 11th-best season in NHL history", "Finished tied for the 11th-best season in NHL history"],
    [162, "Would be the 12th-best season in NHL history", "Finished as the 12th-best season in NHL history"],
    [152, "Would tie for the 16th-best season in NHL history", "Finished tied for the 16th-best season in NHL history"],
    [100, "Would be outside the top 16 seasons in NHL history", "Finished outside the top 16 seasons in NHL history"],
  ];
  for (const [pts, live, finished] of cases) {
    assert.equal(seasonRankText(pts, HISTORY_PTS, false), live);
    assert.equal(seasonRankText(pts, HISTORY_PTS, true), finished);
  }
});

// ---- visitDelta: "since your last visit" ----

const now = { completed: 36, points: 75, proj: 175 };
const snap = fields => ({ v: 1, completed: 34, points: 71, proj: 170, ...fields });

test("visitDelta: no snapshot or a malformed one is a first visit", () => {
  assert.equal(visitDelta(null, now), null);
  assert.equal(visitDelta(undefined, now), null);
  assert.equal(visitDelta("x", now), null);
  assert.equal(visitDelta(42, now), null);
  assert.equal(visitDelta(snap({ v: 2 }), now), null);
  assert.equal(visitDelta(snap({ v: undefined }), now), null);
  assert.equal(visitDelta(snap({ completed: "34" }), now), null);
  assert.equal(visitDelta(snap({ points: -1 }), now), null);
  assert.equal(visitDelta(snap({ proj: 170.5 }), now), null);
  assert.equal(visitDelta(snap({ proj: NaN }), now), null);
  assert.equal(visitDelta(snap({ points: null }), now), null);
  const noProj = snap();
  delete noProj.proj;
  assert.equal(visitDelta(noProj, now), null);
});

test("visitDelta: no delta without a new game", () => {
  // Equal: nothing new. Greater: the season rolled over or data was fixed.
  assert.equal(visitDelta(snap({ completed: 36 }), now), null);
  assert.equal(visitDelta(snap({ completed: 80 }), now), null);
});

test("visitDelta: projection up", () => {
  assert.deepEqual(visitDelta(snap(), now),
    { dir: "up", from: 170, text: "↑ 5 since your last visit · +4 pts in 2 games" });
});

test("visitDelta: projection down", () => {
  assert.deepEqual(visitDelta(snap({ proj: 180, points: 75 }), now),
    { dir: "down", from: 180, text: "↓ 5 since your last visit · +0 pts in 2 games" });
});

test("visitDelta: projection unchanged", () => {
  assert.deepEqual(visitDelta(snap({ proj: 175, points: 73 }), now),
    { dir: "same", from: 175, text: "No change in pace since your last visit · +2 pts in 2 games" });
});

test("visitDelta: one point in one game is singular", () => {
  assert.equal(visitDelta(snap({ completed: 35, points: 74 }), now).text,
    "↑ 5 since your last visit · +1 pt in 1 game");
});
