// Checks on index.html's inline script that need a JavaScript engine. It's
// parsed, not run: there's no DOM here.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const Core = require("../../docs/core.js");

const page = fs.readFileSync(path.join(__dirname, "..", "..", "docs", "index.html"), "utf8");
const script = page.match(/<script>([\s\S]*?)<\/script>/)[1];

test("the inline script parses", () => {
  assert.doesNotThrow(() => new vm.Script(script, { filename: "index.html" }));
});

test("core.js exports every name the page takes from it", () => {
  const names = script.match(/const \{([^}]*)\} = Core;/)[1].split(",").map(s => s.trim()).filter(Boolean);
  assert.ok(names.length > 10);
  assert.deepEqual(names.filter(n => Core[n] === undefined), []);
});

test("every element the script looks up by id exists", () => {
  const ids = new Set([...script.matchAll(/getElementById\("([^"]+)"\)/g)].map(m => m[1]));
  const markup = page.slice(0, page.indexOf("<script>"));
  assert.ok(ids.size > 10);
  assert.deepEqual([...ids].filter(id => !markup.includes(`id="${id}"`)), []);
});

test("the dial's marks sit where dialAngle puts them", () => {
  // The dial is centred on (200, 190) and starts at 150 degrees, clockwise
  // from 3 o'clock.
  const marks = [...page.matchAll(
    /<g class="dial-mark"[^>]*><line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="([\d.]+)" \/>.*?class="n">(\d+)</g)];
  assert.deepEqual(marks.map(m => Number(m[5])), [Core.CAREER_BEST, Core.GOAL, Core.RECORD]);
  for (const [, x1, y1, x2, y2, points] of marks) {
    for (const [x, y] of [[x1, y1], [x2, y2]]) {
      const drawn = (Math.atan2(y - 190, x - 200) * 180 / Math.PI + 360 - 150) % 360;
      assert.ok(Math.abs(drawn - Core.dialAngle(Number(points))) < 0.5, `${points} is drawn at ${drawn}`);
    }
  }
  const lengths = [...page.matchAll(/<path [^>]*pathLength="(\d+)"/g)].map(m => Number(m[1]));
  assert.deepEqual(new Set(lengths), new Set([Core.DIAL_MAX]));
});

test("the milestones match the history table and his best season", () => {
  const table = [...script.match(/const HISTORY = \[([\s\S]*?)\];/)[1].matchAll(/pts: (\d+)/g)].map(m => Number(m[1]));
  assert.equal(Math.max(...table), Core.RECORD);
  assert.equal(Core.BEST_SEASON.points.reduce((a, b) => a + b), Core.CAREER_BEST);
});
