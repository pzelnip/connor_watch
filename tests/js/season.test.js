// Tests for the season logic in docs/core.js that the page draws from:
// enrichGames, computeStreaks, rankRows and halfwayStats.
// Run with: node --test tests/js/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { TEAMS, TEAM_COLORS, enrichGames, computeStreaks, rankRows, halfwayStats } = require("../../docs/core.js");

test("every team has a colour, and nothing else does", () => {
  assert.deepEqual(Object.keys(TEAM_COLORS).sort(), Object.keys(TEAMS).sort());
});

// Games in the shape the page has after enrichGames().
const played = (goals, assists, n) => ({ completed: true, played: true, goals, assists, game_num: n });
const missed = n => ({ completed: true, played: false, goals: 0, assists: 0, game_num: n });

// Completed games with total_points_to_date filled in, as enrichGames does.
function withTotals(games) {
  let total = 0;
  return games.map(g => ({ ...g, total_points_to_date: (total += g.goals + g.assists) }));
}

// ---- enrichGames ----

test("enrichGames fills in a played, a missed, an OT and an upcoming game in place", () => {
  const games = [
    { id: 1, date: "2026-10-08", oppon: "CGY", home: true, played: true,
      edm_score: 4, opp_score: 2, g: 1, a: 2, sog: 5, "+/-": 1, toi: "21:30", ppp: 1 },
    { id: 2, date: "2026-10-10", oppon: "VAN", home: false, played: false,
      edm_score: 1, opp_score: 3 },
    { id: 3, date: "2026-10-12", oppon: "TOR", home: true, played: true,
      edm_score: 3, opp_score: 2, ot: "OT", g: 0, a: 1, sog: 2, "+/-": 0, toi: "24:01" },
    { id: 4, date: "2026-10-14", oppon: "XYZ", home: false, played: false },
  ];
  const originals = [...games];
  enrichGames(games);
  originals.forEach((g, i) => assert.equal(games[i], g, "objects changed in place"));

  const [first, miss, ot, upcoming] = games;
  assert.equal(first.opponent_abbrev, "CGY");
  assert.equal(first.opponent_full, "Calgary Flames");
  assert.equal(first.home_game, true);
  assert.equal(first.oilers_score, 4);
  assert.equal(first.opponent_score, 2);
  assert.equal(first.decided_in, "REG");
  assert.equal(first.plus_minus, 1);
  assert.equal(first.power_play_points, 1);
  assert.equal(first.shots, 5);
  for (const short of ["oppon", "home", "edm_score", "opp_score", "g", "a", "sog", "+/-", "ppp"]) {
    assert.ok(!(short in first), `${short} left behind`);
  }
  assert.equal(first.game_num, 1);
  assert.equal(first.completed, true);
  assert.equal(first.total_points_to_date, 3);

  assert.equal(miss.completed, true);
  assert.equal(miss.played, false);
  assert.equal(miss.goals, 0);
  assert.equal(miss.assists, 0);
  assert.equal(miss.total_points_to_date, 3);

  assert.equal(ot.decided_in, "OT");
  assert.equal(ot.total_points_to_date, 4);
  assert.equal(ot.game_num, 3);

  assert.equal(upcoming.completed, false);
  assert.equal(upcoming.goals, null);
  assert.equal(upcoming.assists, null);
  assert.equal(upcoming.total_points_to_date, null);
  assert.equal(upcoming.oilers_score, null);
  assert.equal(upcoming.opponent_score, null);
  assert.equal(upcoming.decided_in, null);
  assert.equal(upcoming.opponent_full, "XYZ", "an unknown team falls back to its abbreviation");
});

// ---- computeStreaks ----

test("a missed game in the middle of a streak doesn't break it", () => {
  const games = [played(1, 0, 1), played(0, 1, 2), missed(3), played(2, 0, 4)];
  const { current, best } = computeStreaks(games);
  assert.equal(current.len, 3);
  assert.equal(current.pts, 4);
  assert.equal(current.start, games[0]);
  assert.equal(current.end, games[3]);
  assert.equal(best, current);
});

test("a pointless game ends the streak", () => {
  const games = [played(1, 0, 1), played(0, 0, 2), played(0, 1, 3)];
  const { current, best } = computeStreaks(games);
  assert.equal(current.len, 1);
  assert.equal(current.start, games[2]);
  assert.equal(best.start, games[0]);
});

test("equal-length streaks: the earliest is the best", () => {
  const games = [
    played(1, 0, 1), played(1, 0, 2), played(0, 0, 3),
    played(3, 3, 4), played(3, 3, 5),
  ];
  const { current, best } = computeStreaks(games);
  assert.equal(best.start, games[0]);
  assert.equal(best.len, 2);
  assert.equal(current.start, games[3]);
});

test("no streak without a point", () => {
  assert.deepEqual(computeStreaks([played(0, 0, 1), missed(2)]), { current: null, best: null });
  assert.deepEqual(computeStreaks([]), { current: null, best: null });
});

// ---- rankRows ----

const season = (player, season, pts) => ({ player, season, pts });
const HISTORY = [
  season("Wayne Gretzky", "1985–86", 215),
  season("Wayne Gretzky", "1981–82", 212),
  season("Mario Lemieux", "1988–89", 199),
  season("Connor McDavid", "2022–23", 153),
  season("Phil Esposito", "1970–71", 152),
];
const projected = pts => ({ ...season("Connor McDavid", "2026–27", pts), projected: true });
const ranks = rows => rows.map(r => `${r.tied ? "T-" : ""}${r.rank} ${r.player} ${r.season}`);

test("rankRows sorts best first and ranks with ties", () => {
  const rows = rankRows([...HISTORY, season("Someone", "2000–01", 199)], false);
  assert.deepEqual(ranks(rows), [
    "1 Wayne Gretzky 1985–86",
    "2 Wayne Gretzky 1981–82",
    "T-3 Mario Lemieux 1988–89",
    "T-3 Someone 2000–01",
    "5 Connor McDavid 2022–23",
    "6 Phil Esposito 1970–71",
  ]);
});

test("a projected row tying a season ranks ahead of it, both tied at the same rank", () => {
  const rows = rankRows([...HISTORY, projected(199)], false);
  assert.deepEqual(ranks(rows).slice(2, 4), [
    "T-3 Connor McDavid 2026–27",
    "T-3 Mario Lemieux 1988–89",
  ]);
  // Whichever order the input is in.
  assert.deepEqual(ranks(rankRows([projected(199), ...HISTORY], false)), ranks(rows));
});

test("rankRows keeps each row's other fields", () => {
  // The page passes the projected row's banked points (for its bar) this way.
  for (const bestOnly of [false, true]) {
    const rows = rankRows([...HISTORY, { ...projected(175), banked: 75, logo: "EDM" }], bestOnly);
    const row = rows.find(r => r.projected);
    assert.equal(row.banked, 75);
    assert.equal(row.logo, "EDM");
    assert.equal(row.pts, 175);
  }
});

test("rankRows doesn't reorder the rows it's given", () => {
  const input = [...HISTORY].reverse();
  const copy = [...input];
  rankRows(input, true);
  assert.deepEqual(input, copy);
});

test("best-only drops McDavid's 2022–23 once the projection beats 153", () => {
  const rows = rankRows([...HISTORY, projected(160)], true);
  assert.deepEqual(ranks(rows), [
    "1 Wayne Gretzky 1985–86",
    "2 Mario Lemieux 1988–89",
    "3 Connor McDavid 2026–27",
    "4 Phil Esposito 1970–71",
  ]);
});

test("best-only keeps McDavid's 2022–23 while the projection is below 153", () => {
  const mcdavid = pts => rankRows([...HISTORY, projected(pts)], true)
    .filter(r => r.player === "Connor McDavid").map(r => r.season);
  assert.deepEqual(mcdavid(152), ["2022–23", "2026–27"]);
  // A tie counts as his best: the projected row sorts ahead of an equal total.
  assert.deepEqual(mcdavid(153), ["2026–27"]);
});

// ---- halfwayStats ----

test("halfwayStats is null before the halfway game", () => {
  const completed = withTotals(Array.from({ length: 41 }, (_, i) => played(1, 1, i + 1)));
  assert.equal(halfwayStats(completed, 42), null);
  assert.equal(halfwayStats([], 42), null);
});

test("halfwayStats at exactly the halfway game", () => {
  // 40 played (1G 1A each) and 2 missed: 80 points in 40 games.
  const completed = withTotals([
    ...Array.from({ length: 20 }, (_, i) => played(1, 1, i + 1)),
    missed(21), missed(22),
    ...Array.from({ length: 20 }, (_, i) => played(1, 1, i + 23)),
  ]);
  assert.deepEqual(halfwayStats(completed, 42), {
    pts1: 80, gp1: 40, rate1: 2, paceThen: 80 + 2 * 42,
    goals1: 40, assists1: 40, diff: -20,
    second: { games: 0, gp: 0, pts: 0, rate: null, trend: null },
  });
});

test("halfwayStats with second-half games he hasn't played", () => {
  const completed = withTotals([
    ...Array.from({ length: 42 }, (_, i) => played(2, 1, i + 1)),
    missed(43), missed(44),
  ]);
  const h = halfwayStats(completed, 42);
  assert.equal(h.diff, 26);
  assert.deepEqual(h.second, { games: 2, gp: 0, pts: 0, rate: null, trend: null });
});

test("halfwayStats compares the second half's rate with the first's", () => {
  const first = Array.from({ length: 42 }, (_, i) => played(1, 1, i + 1)); // 2.00 per game
  for (const [line, trend] of [[[2, 1], "up from"], [[1, 0], "down from"], [[0, 2], "level with"]]) {
    const h = halfwayStats(withTotals([...first, played(...line, 43), missed(44)]), 42);
    assert.equal(h.second.trend, trend);
    assert.equal(h.second.games, 2);
    assert.equal(h.second.gp, 1);
    assert.equal(h.second.pts, line[0] + line[1]);
    assert.equal(h.second.rate, line[0] + line[1]);
  }
});
