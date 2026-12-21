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
