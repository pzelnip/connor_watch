// Tests for docs/core.js. Run with: node --test tests/js/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { plural, project, projectAt } = require("../../docs/core.js");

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
