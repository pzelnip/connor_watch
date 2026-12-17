# Improvement plan (2d11f5c3)

Two earlier runs (decddfd5, 55c80edc) hardened the scraper, `update.sh`, CI
and the page's pure logic, and their items have all landed. Since then the
work has been on the page: the next-game card got arrows and a "back to next
game" button, the chart got the 2022–23 comparison line and tooltips past
the current game, and logos got loading spinners. This plan looks mostly at
that newer page code, and at what a viewer sees in a tab left open.

Nothing here touches `scrape.py`'s guard or `update.sh`. The items don't
depend on each other in code, but implement them in order 1 → 5: item 5
owns every README change and documents items 1 and 4 once they've
landed. Items 1–3 all edit the
inline script in `docs/index.html`, so landing them one at a time keeps
each diff small.

Each item ends with `./run_tests.sh` passing (and `make lint` where it
touches Python or shell).

---

## 1. Reload a long-open tab when `games.json` changes

**Rationale.** The site exists to track a live season, and `update.sh`
pushes new data hourly. But the page fetches `games.json` once, in
`main()`. A tab left open (a common way to use a dashboard like this) keeps
showing the old projection, streaks and chart until the viewer reloads by
hand. The next-game card is the worst case: `startNextGameTicker` keeps its
"Today"/"Tomorrow" label current, but the game itself never moves on. So a
game played two days ago still says "Today" (see `whenText`, which shows
"Today" for any past day because it expects the next scrape to replace
it). The README already says the next-game label is refreshed when the tab
is looked at again. The data should be too.

**Design.** Re-running `main()` in place isn't safe: it adds event
listeners, a `ResizeObserver` and timers each time it runs. A reload is
simpler and reuses the tested first-load path.

- In `main()`, keep the text of the `games.json` response that was
  rendered: read it with `resp.text()`, then `JSON.parse` it, instead of
  `resp.json()`.
- Add `checkForNewData()`. It fetches `games.json` with
  `{ cache: "no-cache" }` (GitHub Pages answers with a cheap 304 when
  nothing changed). If the response is OK and its text differs from the
  loaded text, it calls `location.reload()`. It ignores any error: the
  page already has data, and the next check tries again.
- Add `startDataWatcher()`, which registers the triggers once. It is
  called once, at the end of `main()`'s successful path, so the
  load-error, empty-games and not-started early returns never register it.
  In those states a manual reload is the remedy the page already suggests.
  There are three triggers, all going through one rate-limited
  `maybeCheck()`:
  - `visibilitychange` when `!document.hidden`;
  - `focus` (the same hooks `startNextGameTicker` uses);
  - a `setInterval` every 15 minutes whose callback returns at once if
    `document.hidden`. Timers still fire, throttled, in hidden tabs, so
    this guard is what keeps a hidden tab from reloading.
- `maybeCheck()` returns unless `!document.hidden`,
  `dueForCheck(lastCheckMs, Date.now(), 10 * 60e3)` is true, and no check
  is in flight. It sets `lastCheckMs = Date.now()` and an in-flight flag
  *before* starting the fetch, and clears the flag in a `finally`. So the
  `focus` and `visibilitychange` events that often fire together, or an
  interval tick at the same moment, never make two requests. A failed
  check still counts toward the rate limit.
- The 10-minute gap keeps request volume trivial. It also limits reloads
  if two CDN edges serve different versions for a while.
- Never reload a hidden tab. Checks only run while the tab is visible:
  when it becomes visible, or on the interval while it is. Content doesn't
  jump in a tab nobody is looking at. A reload happens at most once per
  10 minutes, and only when the data actually changed.
- Store the loaded text only on the successful render path. On a change,
  call `location.reload()` and nothing else. Don't change the DOM first.
- Put the rate-limit decision in `core.js` as a pure function,
  `dueForCheck(lastCheckMs, nowMs, minGapMs)`, exported from `Core`, so
  it's tested. It returns `true` when `lastCheckMs` is `null` (no check
  yet), otherwise `nowMs - lastCheckMs >= minGapMs`. The times come in as
  arguments, as with the other core functions.
- The README line for this goes in with item 5 (see there).

**Files.** `docs/index.html` (inline script), `docs/core.js`,
`tests/js/core.test.js`, `tests/test_page.py` (structural check, below).

**Verify.**
- `tests/js/core.test.js`: `dueForCheck(null, …)` is true. It is false
  under the gap, and true at the gap and past it.
- `tests/test_page.py`, in the style of the existing `PlaceholderTest`
  checks:
  - `function_source(page, "main")` reads the response with `.text()` and
    doesn't use `resp.json()`.
  - `startDataWatcher()` is called exactly once in `main`, after the
    `getElementById("cards").innerHTML` assignment, so it comes after
    every early return.
  - `function_source(page, "checkForNewData")` contains
    `location.reload()`.
  - `function_source(page, "startDataWatcher")` contains
    `"visibilitychange"`, `setInterval` and `document.hidden`.
- By hand: `./dev_server.sh`, open the page, switch to another tab, then
  edit `docs/games.json` (e.g. bump one game's `g`). Switch back: the page
  reloads and shows the new total. Switch away and back without editing:
  no reload, and the network panel shows at most one `games.json` request
  per 10 minutes, even when switching back fires both `focus` and
  `visibilitychange`. Undo the edit with `git checkout docs/games.json`.
  To check quickly, temporarily lower the gap in the call to
  `dueForCheck`, and don't commit that change.

---

## 2. Announce the chart, next-game card and game log changes to screen readers

**Rationale.** Three controls change content that a screen reader doesn't
hear:

- The projection chart is focusable and documents arrow-key navigation
  ("Hover or use the arrow keys…"). But the values appear only in
  `#pace-tip`, a plain `div` outside the `svg`. Its `role="img"` label is
  fixed, so a keyboard and screen-reader user moves through the games and
  hears nothing.
- The next-game card's ‹ / ↺ / › buttons replace `.ng-body`. Nothing
  announces the game now shown.
- The game log's ‹ / › buttons replace `#gl-body`. The `select` updates
  its value, but focus stays on the button, so the new game isn't read
  out.

The page already has the `.visually-hidden` utility (line 164), so the fix
is small and has no visual effect.

**Design.**
- Add one visually hidden live region near the end of `<main>`:
  `<div id="sr-status" class="visually-hidden" role="status" aria-live="polite"></div>`.
- Add `announce(text)` at the top level of the inline script, next to
  `reduceMotion`, which sets the live region's `textContent`. Clear it
  first, then set it on the next animation frame, so repeating the same
  text is still announced. Look the region up there once. It must not be
  inside `renderPaceChart`'s `draw()`: `draw()` reruns on every resize and
  rebuilds the SVG and its handlers.
- Chart: `showAt(i)` *returns* the announcement text, built from the
  tooltip strings it already writes (`tv`, `tl` and `tb` text, joined with
  ". "). `showAt` itself never calls `announce`. Only the `keydown`
  handler (for ← / →) and the `focus` handler call
  `announce(showAt(...))`. The `pointermove` handler keeps calling
  `showAt(nearest(e))` and ignores the result, so hovering never floods
  the screen reader.
- Next game: `showUpcoming(idx)` returns
  `"<label> · Game N, vs/@ Opponent, <date>, <when>"`, built from the
  values it already renders, so the text is never written twice. The
  three buttons' click handlers call `announce(showUpcoming(...))`. The
  initial `showUpcoming(0)` in `renderNextGame` ignores the return value.
- Game log: in the `prev`/`next` click handlers, announce the selected
  option's text (`select.selectedOptions[0].textContent`, built by
  `optionText`). Don't announce on `change` from the `select`, which the
  screen reader already reads.
- Don't announce anything on the first render, which runs during page load.

**Files.** `docs/index.html` (markup and inline script),
`tests/test_page.py`.

**Verify.**
- `tests/test_page.py`: the page has exactly one `role="status"` element
  with `aria-live="polite"` and class `visually-hidden`. In
  `function_source(page, "showAt")` there's no `announce(`. Since
  `showAt` never announces, hovering can't either, whatever the
  `pointermove` handler looks like. `renderPaceChart`'s source contains
  `announce(showAt(`. `renderNextGame` and `setupGameLog` each call
  `announce(`. `announce` is defined once, outside `renderPaceChart`.
  These are substring checks on whole function bodies, not on line
  shapes, so they survive reformatting.
- By hand, with VoiceOver (macOS: ⌘F5) on `./dev_server.sh`: tab to the
  chart, press ← / →, and each game's projection and line is read out.
  Press the next-game › button: the new game is read out. Press the game
  log ‹ button: the new game's option text is read out. Move the mouse
  over the chart: nothing is read. Nothing changes visually.

---

## 3. Let the chart's tooltip reach games 83 and 84 before they're played

**Rationale.** Commit 369d820 made the chart's hover stops run past this
season's last game, so viewers can look ahead along the 2022–23 line. But
the extra stops are built from `best` (`paceSeries(BEST_SEASON.points)`),
which has 82 entries, while this season has 84 games. The hover, arrow
keys and tooltip stop at game 82, even though the result strip under the
chart draws bars for 83 and 84. `showAt` already handles a stop with no
2022–23 match (the "Game 83 and 84 have no match" comment), so only the
stop list is wrong. The stop list is also untested logic in the page
script. Moving it to `core.js`, next to `paceSeries`, fixes that too.

**Design.**
- Add `chartStops(pointXs, totalGames)` to `core.js`, and export it from
  `Core` (and destructure it in the page). It takes the game
  numbers that have a projection point, in order, and returns `[{ x, i }]`:
  one stop per point (`i` = its index into the points), then one stop per
  later game up to `totalGames` (`i` = `null`). The page maps `i` back to
  `points[i]` for `p`.
- In `renderPaceChart`, replace the `best.filter(...)` concatenation with
  `const stops = chartStops(points.map(p => p.x), allGames.length).map(s => ({ x: s.x, p: s.i === null ? null : points[s.i] }));`.
  The page-only point objects stay out of `core.js`. Keep the existing
  `if (!points.length) return;` early return above it. With it,
  `chartStops([], n)` never reaches the chart. Update the comment above it to say the
  stops run to the end of this season's schedule, and that the 2022–23
  line has values only up to game 82.
- No other change to `showAt`. For x = 83 or 84, `b` is undefined and `p`
  is null, so the hover anchors at the top of the plot and the tooltip
  shows "TBD" plus the "Game 83 · … · upcoming" line from `tooltipLine`.

**Files.** `docs/core.js`, `docs/index.html` (`renderPaceChart`),
`tests/js/core.test.js`.

**Verify.**
- `tests/js/core.test.js`: `chartStops([1, 2, 3], 6)` gives stops for
  x = 1–3 with `i` 0–2, then x = 4–6 with `i` null. `chartStops([], 3)` is
  three null stops. A complete season (`chartStops([1..84], 84)`) has no
  null stops. If the first games have no point (he missed games 1–2, so
  `pointXs` starts at 3), the result starts at x = 3, which is today's
  behaviour.
- By hand: `./dev_server.sh`, hover to the right edge of the chart, then
  focus it and hold →. The crosshair reaches games 83 and 84, the tooltip
  reads "TBD" with the upcoming game's date and opponent, and there's no
  2022–23 line in the tooltip for those two games. Games 1–82 behave as
  before.

---

## 4. Test that every logo the page can ask for exists

**Rationale.** The page builds logo paths from data:
`logos/${abbrev}_dark.svg` for every opponent (`TEAMS` in `core.js`, and
whatever `oppon` the API gives), and `logos/${r.logo}_dark.svg` for each
`HISTORY` row, which uses historical variants like `PIT_19921993-19981999`.
The favicon is `logos/EDM_light.svg`. Nothing checks that these files
exist. A typo in a new `HISTORY` row, or a new or renamed franchise added
to `TEAMS`, ships as a broken image (the spinner change only makes it fail
quietly to alt text). The test is cheap and catches this before deploy.

**Design.** A new `LogoTest` class in `tests/test_page.py`, using the
helpers already there (`read`, the `docs/` paths):
- Every key of `TEAMS` in `core.js` (parsed with
  `re.findall(r"\b([A-Z]{3}): \"", ...)` within the `TEAMS = {…}` block)
  has `docs/logos/<KEY>_dark.svg`.
- Every `logo: "…"` in the `HISTORY` array in `index.html` has
  `docs/logos/<logo>_dark.svg`, and there are 16 of them (it's the
  "Top 16" the comment names).
- Every local `href` of a `<link rel="icon">` or
  `<link rel="apple-touch-icon">` in `index.html` exists under `docs/`.
  Today those are `logos/EDM_light.svg` and `favicon.png`, used twice.
- The `TEAMS` regex runs only on the `const TEAMS = { … };` block of
  `core.js`, not the whole file.

Don't check `docs/games.json`'s `oppon` values against `TEAMS` here. The
hourly data commits deploy through the same tests, so a new abbreviation
from the API would block every data update over a missing logo. That's out
of proportion: the page already falls back to the abbreviation and the alt
text.

**Files.** `tests/test_page.py`.

**Verify.** `./run_tests.sh` passes. Then, temporarily, rename one
`HISTORY` logo in `index.html` to a name that doesn't exist, and change
one `TEAMS` key in `core.js`. Each makes exactly the matching test fail,
naming the missing file. Revert both.

---

## 5. Bring the README up to date with the recent page changes and files

**Rationale.** The README is thorough, and the earlier runs kept it
accurate, but it has drifted since:
- The feature list doesn't mention the chart's 2022–23 comparison line,
  or the tooltips that run ahead of the current game.
- The "Files" table is missing `scripts/build.sh`, `scripts/preview.sh`,
  `scripts/lighthouse.sh`, `tests/fixtures/`, `.vscode/`, `CLAUDE.md`,
  `auto-improve.toml` and `.auto-improve/`. Its `Makefile` row says
  "testing, the dev server and cleaning", but the Makefile also has
  `lint`, `preview` and `build`. Its `.gitignore` row omits
  `.update.lock/`, `lighthouse-reports/` and `.vscode/settings.json`.
- Once items 1–4 land, the README should also mention the open-tab
  refresh (item 1) and the logo test (item 4, in "Tests").

**Design.** Edit only the feature list, the "Tests" paragraph and the
"Files" table. Keep the existing style: one short line per row, and the
features in the order they appear on the page.
- `.auto-improve/` gets one row: "Plans, critiques and notes from
  automated improvement runs". Unlike most run artifacts, the earlier
  runs' files under it are tracked (`git ls-files .auto-improve`), so it
  is part of the repository. List the folder only, not its run
  subfolders.
- This item owns every README change in the plan, items 1 and 4's
  included. Mention the open-tab refresh (item 1) and the logo test
  (item 4) only if those items have landed when this one is implemented.
  The implementation order 1 → 5 means they will have. The 2022–23
  comparison line and the look-ahead tooltip are already on the page, so
  document them in any case.

**Files.** `README.md`.

**Verify.** Every path in the Files table exists (`git ls-files` plus the
ignored paths named in `.gitignore`). Every *tracked* top-level file and
directory (from `git ls-files`, so nothing untracked or ignored),
except `LICENSE`, appears in the table. Every Make target in `make help` is named in the `Makefile`
row. The feature list matches the page's sections top to bottom when
viewed with `./dev_server.sh`.

---

## Deferred

- Delete the unused `*_light.svg` logos (only `EDM_light.svg` is used, as the favicon). It's harmless dead weight, and may be kept on purpose for a light theme.
- Keep keyboard focus on the chart when a resize redraws it (`draw()` replaces the focused `svg`). It's rare: it needs a resize while the chart is focused.
- Give the interactive chart better semantics than `role="img"` (e.g. `role="application"` with a description). This is riskier for screen-reader behaviour than item 2's live region, which gets most of the benefit.
- Derive `SEASON_GAMES`/`HALFWAY` and the "84 games" legend from the schedule. Deferred in 55c80edc for the same reasons: rare change, already pinned by tests.
- Handle postponed or rescheduled games explicitly in `build_games` (`gameScheduleState`). There's no evidence of a problem, and sorting by `startTimeUTC` already copes with a moved date.
- Automate the season rollover (detect the next season's schedule and switch without `--season --force`). It happens once a year, and the guard is designed to make it a deliberate act.
- Move the ~800-line inline script into its own file (`docs/app.js`). This has broad churn for organisation alone. `test_page.py`'s `function_source` checks read the inline script and would all need repointing.
- Escape API values put into markup (`Core.esc`). Rejected in both earlier runs because `validate_games` already restricts them; nothing has changed.
- Warn (log only, don't refuse) in `scrape.py` when `oppon` isn't a key of `core.js`'s `TEAMS`. It would catch a new franchise, but it ties the scraper to the page's team list. The page already falls back to the abbreviation.

---

## Rejected feedback

- **Item 5: "don't add untracked `.auto-improve/` artifacts to the Files
  table".** Taken in part. The critique assumes `.auto-improve/` is
  untracked, but the two earlier runs' plans, critiques and notes are
  committed (`git ls-files .auto-improve` lists six files). So the folder
  is part of the repository, and a table that claims to list the
  repository's files should name it. The plan adds one row for the folder
  and none for the run subfolders. The verify step now counts only
  tracked top-level entries, as the critique asked, so untracked or
  ignored paths are never required in the table.
- **Swapping in a deferred item.** The critique suggests none, and none
  is made. The numbered items are unchanged.
