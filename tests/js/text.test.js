// Tests for the game text builders in docs/core.js. Dates are passed in
// already formatted, so these don't depend on locale or time zone.
const test = require("node:test");
const assert = require("node:assert/strict");
const { resultText, optionText, tooltipLine } = require("../../docs/core.js");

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
