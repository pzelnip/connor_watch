# Critique: improvements-2d11f5c3.md (revised)

## Overall

The revision addresses the issues from the previous critique without expanding scope. The plan remains grounded in the current code: `main()` still does the single `fetch("games.json")`/`resp.json()` load and the early returns before rendering; `renderPaceChart` still builds stops from `paceSeries(BEST_SEASON.points)` (82 games) while the page/strip use `allGames.length` (84); the chart tooltip is still a plain `#pace-tip` div outside the SVG; and the README/Makefile/.gitignore drift called out in item 5 is real. No numbered item touches `scrape.py` or `update.sh`. The 5-item limit and the "swap in a deferred item only if clearly better" rule are still satisfied; no deferred item is a better fit.

## Previous issues — resolved

- **Item 1 state/timing:** Now specifies `startDataWatcher()` registered once at the end of `main()`'s successful path (so load-error/empty/not-started early returns never register it), a single `maybeCheck()` gate (`!document.hidden`, `dueForCheck(lastCheckMs, Date.now(), 10 * 60e3)`, and no in-flight check), `lastCheckMs`/in-flight set before fetch and cleared in `finally`, and the 15-minute interval callback returning immediately when hidden. `dueForCheck(null, ...) => true` is explicit, and failed checks count toward the rate limit. This closes the overlap/concurrency and hidden-tab gaps.
- **Item 2 announcement mechanism:** `showAt(i)` now returns the announcement text and never calls `announce`; only the keydown (←/→) and focus handlers announce, while pointermove ignores the return value. `showUpcoming(idx)` returns the label string, click handlers announce it, and the initial render ignores it. `announce()` is top-level (next to `reduceMotion`), looks up the static live region once, and is not inside `draw()`. Game-log prev/next announce the selected option text; `select` change does not. The proposed tests are structural substring checks on whole function bodies, not brittle line-shape checks.
- **Item 3 `chartStops`:** The function is added to `core.js` and exported/destructured through `Core`; the page mapping keeps page-only point objects out of core; the existing `if (!points.length) return;` remains. The edge cases named (null first-check equivalent not applicable here, empty points, complete 84-game season, missed-first-games starting at x=3) are covered by the planned tests.
- **Item 4 icon checks:** The test now covers all local `<link rel="icon">` / `<link rel="apple-touch-icon">` hrefs under `docs/`, and scopes the TEAMS regex to the `const TEAMS = { … };` block. The `games.json` opponent exclusion remains justified.
- **Item 5 `.auto-improve/` ownership:** The plan now correctly treats `.auto-improve/` as a tracked repository folder (earlier run files are committed) while listing only the folder row, and the verify step counts tracked top-level entries (`git ls-files`) so untracked/ignored paths are not required. It also makes item 5 the single owner of README changes, including items 1/4 when landed.

## Remaining notes (non-blocking)

- Item 1's interval (15 min) and rate-limit gap (10 min) are intentionally different; the text is slightly dense but not contradictory. The hidden-tab guard on both the interval callback and `maybeCheck()` is redundant and harmless.
- Item 2's `announce()` will run inside the DOMContentLoaded handler scope (where the script already operates), so the static `#sr-status` element will exist when looked up.
- Item 5's "tracked top-level file and directory" wording is informal (git tracks files), but the explicit `git ls-files` verification makes the intent clear.

No risky or low-value numbered item remains, no missing implementation step is blocking, and the ordering/ownership notes are now coherent.

VERDICT: NO_MAJOR_ISSUES
