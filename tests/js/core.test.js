// Tests for docs/core.js. Run with: node --test tests/js/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { dialAngle, plural, project, projectAt, BEST_SEASON, paceSeries, chartStops, bestSeasonLine, projectSplit, heroNote, chaseText, seasonLabel, dueForCheck, whatIfTotal } = require("../../docs/core.js");

// Shared with tests/test_prerender.py, so core.js and prerender.py are checked
// against the same expected numbers and text.
const CASES = JSON.parse(fs.readFileSync(
  path.join(__dirname, "..", "fixtures", "prerender_cases.json"), "utf8"));

// Games in the shape the page has after enrichGames().
const playedGame = (goals, assists) => ({ completed: true, played: true, goals, assists });
const missedGame = () => ({ completed: true, played: false, goals: 0, assists: 0 });
const upcomingGame = () => ({ completed: false, played: false, goals: null, assists: null });

test("plural", () => {
  assert.equal(plural(0, "game"), "games");
  assert.equal(plural(1, "game"), "game");
  assert.equal(plural(2, "game"), "games");
});

test("project with no games played returns the current total", () => {
  assert.equal(project(0, 0, 84), 0);
  assert.equal(project(5, 0, 40), 5);
  assert.ok(!Number.isNaN(project(0, 0, 0)));
});

test("project adds the per-game rate over the remaining games", () => {
  assert.equal(project(30, 12, 70), 30 + 2.5 * 70);
  assert.equal(project(30, 12, 0), 30);
});

test("projectAt after the last completed game matches project", () => {
  const games = [
    playedGame(1, 2), playedGame(0, 0), missedGame(), playedGame(2, 1),
    missedGame(), playedGame(0, 3), upcomingGame(), upcomingGame(), upcomingGame(),
  ];
  const completed = games.filter(g => g.completed);
  const played = completed.filter(g => g.played);
  const points = played.reduce((s, g) => s + g.goals + g.assists, 0);
  const remaining = games.length - completed.length;

  // completed.length is the projection after the last completed game (what
  // the hero shows); completed.length - 1 would be the one before it.
  assert.equal(projectAt(games, completed.length), project(points, played.length, remaining));
  assert.notEqual(projectAt(games, completed.length - 1), project(points, played.length, remaining));
});

test("projectAt before any game played is 0", () => {
  assert.equal(projectAt([missedGame(), upcomingGame()], 1), 0);
  assert.equal(projectAt([upcomingGame()], 0), 0);
});

test("BEST_SEASON is his 153 points over 82 games", () => {
  assert.equal(BEST_SEASON.points.length, 82);
  assert.equal(BEST_SEASON.points.reduce((s, p) => s + p, 0), 153);
});

test("paceSeries projects each game over the season's own length and ends on the total", () => {
  const series = paceSeries([2, 0, 1, 1]);
  assert.deepEqual(series.map(p => p.x), [1, 2, 3, 4]);
  assert.deepEqual(series.map(p => p.y), [8, 4, 4, 4]);
  assert.equal(paceSeries(BEST_SEASON.points).at(-1).y, 153);
});

test("projectSplit takes assists from rounded points so they add up", () => {
  // Projections are 1.5, 1.5 and 3; rounded separately they'd show 2 + 2 = 3.
  assert.deepEqual(projectSplit(1, 1, 2, 1), { g: 2, a: 1, pts: 3 });
});

test("projectSplit with no games played returns the current totals", () => {
  assert.deepEqual(projectSplit(0, 0, 0, 50), { g: 0, a: 0, pts: 0 });
});

test("projectSplit always adds up, with no negative assists", () => {
  const counts = [0, 1, 2, 3, 7, 37, 64, 120];
  let cases = 0;
  for (const goals of counts) for (const assists of counts)
    for (const gp of [0, 1, 2, 3, 41, 42, 83, 84]) for (const remaining of [0, 1, 2, 41, 83]) {
      if (gp + remaining > 84) continue;
      const { g, a, pts } = projectSplit(goals, assists, gp, remaining);
      const at = `goals=${goals} assists=${assists} gp=${gp} remaining=${remaining}`;
      assert.equal(g + a, pts, at);
      assert.ok(a >= 0, at);
      cases++;
    }
  assert.ok(cases > 1000);
});

test("whatIfTotal: 82 points with 45 games left", () => {
  assert.equal(whatIfTotal(82, 45, 2.62), 200);
  assert.equal(whatIfTotal(82, 45, 2.61), 199);
  assert.equal(whatIfTotal(82, 45, 2.96), 215);
  // At his exact rate it's the hero's own projection.
  assert.equal(whatIfTotal(82, 45, 82 / 39), projectSplit(26, 56, 39, 45).pts);
});

test("whatIfTotal with no games remaining is the current total", () => {
  assert.equal(whatIfTotal(150, 0, 3.5), 150);
});

const chase = (points, projPoints, remaining, perGame) =>
  chaseText({ points, projPoints, remaining, perGame });

test("chaseText: final, new record", () => {
  assert.match(chase(216, 216, 0, 2.6), /Finished with <b>216<\/b>, a new NHL record\./);
});

test("chaseText: final, level with the record at exactly 215", () => {
  const text = chase(215, 215, 0, 2.6);
  assert.match(text, /Finished with <b>215<\/b>, level with Gretzky's record\./);
  assert.doesNotMatch(text, /new/);
});

test("chaseText: final, 200+ but short of the record", () => {
  assert.match(chase(214, 214, 0, 2.6), /<b>1<\/b> short of Gretzky's 215/);
});

test("chaseText: final, exactly 200", () => {
  assert.match(chase(200, 200, 0, 2.4), /<b>15<\/b> short of Gretzky's 215/);
});

test("chaseText: final, under 200", () => {
  assert.match(chase(199, 199, 0, 2.4), /<b>1<\/b> short of 200/);
});

test("chaseText: live, past the record", () => {
  const text = chase(216, 230, 5, 2.5);
  assert.match(text, /<b>216<\/b> points: past Gretzky's record of 215 with <b>5<\/b> games to go\./);
  assert.doesNotMatch(text, /new NHL record/);
});

test("chaseText: live, level with the record", () => {
  assert.match(chase(215, 228, 5, 2.5),
    /<b>215<\/b> points: level with Gretzky's record with <b>5<\/b> games to go\./);
});

test("chaseText: live, on pace for 200+", () => {
  const text = chase(150, 205, 20, 2.4);
  assert.match(text, /On pace for <b>200\+<\/b>/);
  assert.match(text, /<b>65<\/b> more/);
  assert.match(text, /<b>3\.25<\/b> per game/);
});

test("chaseText: live, below 200 pace", () => {
  const text = chase(100, 180, 30, 2.0);
  assert.match(text, /To reach 200 he needs <b>100<\/b> more/);
  assert.match(text, /against his <b>2\.00<\/b>/);
});

test("chaseText: one game left says game, not games", () => {
  const text = chase(199, 201, 1, 2.6);
  assert.match(text, /<b>1<\/b> game[ )]/);
  assert.doesNotMatch(text, /games/);
});

for (const c of CASES) {
  test(`shared prerender case: ${c.name}`, () => {
    const { points, gp, missed, remaining, total, goals, assists } = c.inputs;
    assert.equal(heroNote({ points, gp, missed, remaining, total }), c.hero_note);
    assert.equal(Math.round(project(points, gp, remaining)), c.projected);
    assert.equal(projectSplit(goals, assists, gp, remaining).pts, c.projected);
  });
}

test("seasonLabel", () => {
  // prerender.py's season_label must agree; see tests/test_prerender.py.
  assert.equal(seasonLabel("20262027"), "2026–27");
  for (const bad of ["2026", "2026202x", "202620270", "", null, undefined, 20262027]) {
    assert.equal(seasonLabel(bad), null, String(bad));
  }
});

test("bestSeasonLine gives 2022-23's total, that game's points and projection", () => {
  assert.equal(bestSeasonLine(1), "4 pts after game 1 of 2022–23 (+4 that game) · 328 projected");
  assert.equal(bestSeasonLine(82), "153 pts after game 82 of 2022–23 (+1 that game) · 153 projected");
});

test("chartStops: a stop per point, then one per game left", () => {
  assert.deepEqual(chartStops([1, 2, 3], 6), [
    { x: 1, i: 0 }, { x: 2, i: 1 }, { x: 3, i: 2 },
    { x: 4, i: null }, { x: 5, i: null }, { x: 6, i: null },
  ]);
});

test("chartStops: no points gives only null stops", () => {
  assert.deepEqual(chartStops([], 3), [{ x: 1, i: null }, { x: 2, i: null }, { x: 3, i: null }]);
});

test("chartStops: a complete season has no null stops", () => {
  const xs = Array.from({ length: 84 }, (_, k) => k + 1);
  const stops = chartStops(xs, 84);
  assert.equal(stops.length, 84);
  assert.ok(stops.every((s, k) => s.x === k + 1 && s.i === k));
});

test("chartStops: reaches games past 2022-23's 82", () => {
  const stops = chartStops([1, 2], 84);
  assert.equal(stops.length, 84);
  assert.deepEqual(stops.at(-1), { x: 84, i: null });
});

test("chartStops: starts at the first point when early games have none", () => {
  // He missed games 1 and 2, so the first point is game 3.
  const stops = chartStops([3, 4], 6);
  assert.deepEqual(stops.map(s => s.x), [3, 4, 5, 6]);
  assert.deepEqual(stops.map(s => s.i), [0, 1, null, null]);
});

test("dueForCheck: always before the first check", () => {
  assert.equal(dueForCheck(null, 0, 600000), true);
  assert.equal(dueForCheck(null, 1e12, 600000), true);
});

test("dueForCheck: not under the gap, then at and past it", () => {
  const last = 1_000_000;
  assert.equal(dueForCheck(last, last, 600000), false);
  assert.equal(dueForCheck(last, last + 599999, 600000), false);
  assert.equal(dueForCheck(last, last + 600000, 600000), true);
  assert.equal(dueForCheck(last, last + 900000, 600000), true);
});

test("dialAngle covers 240 degrees and stops at the ends", () => {
  assert.equal(dialAngle(0), 0);
  assert.equal(dialAngle(115), 120);
  assert.equal(dialAngle(230), 240);
  assert.equal(dialAngle(-5), 0);
  assert.equal(dialAngle(300), 240);
});
