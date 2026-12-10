# Improvement plan (decddfd5)

Baseline at the time of writing: `./run_tests.sh` passes (65 Python tests;
26 JavaScript tests pass, 1 skipped).

Items are ordered roughly by value: data correctness and alerting first, then
test coverage, then cleanups. Several items edit the same files, so follow
the order in "Ordering and dependencies" below rather than doing them in any
order.

## Ordering and dependencies

- **1 then 8, in sequence.** Both edit `scrape.py` and `tests/test_scrape.py`
  around `build_games` and `check_games`. 9c (retries) also edits
  `fetch_json`. Do it after 1, since 1's "unavailable" semantics apply after
  the retries are used up.
- **2 before 5.** Settle `update.sh`'s trap and lock design before shellcheck
  fixes touch the same script. 9b edits `dev_server.sh`, which 5 also lints,
  so do 9b before 5 or together with it.
- **4 → 7 → 6, with 9a anywhere in between.** These all edit
  `docs/index.html`, `docs/core.js`, `prerender.py` and the JS tests. Item 4
  moves the logic, 7 adds `heroNote` and the shared fixture, and 6 then
  threads the season through code that has already moved.
- **3 and 9d** are independent.

---

## 1. Don't record a played game as "did not play" when the box score fetch fails

**Rationale.** `fetch_boxscore_stats` in `scrape.py` catches
`(OSError, ValueError)` and returns `None`. It also returns `None` when the
box score loads and McDavid isn't in it (he didn't dress). `build_games`
can't tell these apart. More than `LOG_LAG` (12 h) after puck drop, a final
game missing from the game log whose box score fetch fails for a transient
reason (timeout, 5xx, rate limit) is written as `played: false` with a final
score. `check_games` allows one new missed game per run, so this false DNP
passes the guard, gets pushed, and the live site shows a DNP and a lower
projection until a later run corrects it.

**Change.**
- Add `class BoxscoreUnavailable(Exception)`. In `fetch_boxscore_stats`,
  raise it (chained with `from e`) only for transport and decode failures:
  `OSError` (which covers `URLError`, `HTTPError` and timeouts) and
  `json.JSONDecodeError`. `None` keeps meaning "the box score loaded and he
  isn't in it".
- Structural surprises stay loud. A box score that loads but lacks
  `playerByGameStats`, or whose player entry lacks `goals` etc., must not be
  treated as "unavailable". Today the missing per-player keys raise
  `KeyError` and fail the run, and that stays. Change the outer
  `box.get("playerByGameStats", {})` to `box["playerByGameStats"]` so a
  schema change fails loudly instead of reading as "didn't dress".
- In `build_games`, catch `BoxscoreUnavailable` at the call site. The game
  then stays upcoming: no `edm_score`/`opp_score`/`ot`, `played: false`, and
  not counted as completed, whatever `LOG_LAG` says. It is added to
  `pending`.
- **Tradeoff (deliberate).** Until a later run succeeds, that game also
  loses its final score on the site and still shows as the next game. That
  is better than publishing a false DNP. It self-heals on the next
  successful run, and `check_games`' "completed game missing" check only
  trips if the game was already completed in the old file. If it was, the
  run is refused and the old file stays, which is also correct.
- `pending` entries get a reason. Return `(game, reason)` pairs, with
  reason `"log lag"` or `"box score unavailable"`. `main()` currently prints,
  per game, "`<date> vs <opp>` is final but not in the game log yet; left as
  upcoming". Keep that for log lag, and print "is final but its box score
  couldn't be fetched (`<error>`); left as upcoming" for the new case.
- Update the `build_games` docstring, the return-value description and the
  module docstring.

**Files.** `scrape.py`, `tests/test_scrape.py` (the `FakeBoxscore` helper
gains a way to raise `BoxscoreUnavailable` for given ids; existing tests that
use `None` to mean "absent" keep doing so).

**Verify.**
- New test: a final game more than 12 h old, not in the game log, whose box
  score stand-in raises `BoxscoreUnavailable`. It comes back in `pending`
  with reason "box score unavailable", has no `edm_score`, and isn't counted
  as missed by `_summary`.
- New test: `fetch_boxscore_stats` with `fetch_json` patched to raise
  `OSError`, then `json.JSONDecodeError`, raises `BoxscoreUnavailable` both
  times. With a payload missing `playerByGameStats` it raises `KeyError`.
- Existing test: the box score loaded with the player absent is still
  `played: false` with a score.
- `./run_tests.sh` passes.

---

## 2. Alert from `update.sh` on every failure, not only scrape failures

**Rationale.** `update.sh` runs under `set -e`, and only the `scrape.py` call
is wrapped so it can alert. If `git pull --rebase` (conflict, network, auth),
`git commit` or `git push` fails, the script exits with only a line in the
cron log. This is the unattended path, so new data silently stops reaching
the site. There are also two further holes:
- **Stranded commit.** If `git commit` succeeds and `git push` fails, the
  next run pulls, scrapes, sees no diff in `docs/games.json` (the change is
  already committed locally), prints "No new data" and exits 0. The commit
  is never pushed.
- **Overlap.** A run that hangs on the network can overlap the next hourly
  run, and both pull, commit and push at once.

**Change.**
- **Payload without Python.** Replace the `uv run python` JSON builder in
  `alert()` with a POSIX `json_string` function: escape `\` and `"` with
  `sed`, turn newlines into `\n`, and strip other control characters with
  `tr -d`. Then `alert` works before `UV_PYTHON` is known, or when mise or uv
  is broken. If `curl` is missing, `alert` returns non-zero and logs "can't
  alert: curl not found". It is best-effort, as now.
- **One alert path.** Track the current step in a `STEP` variable (`mise`,
  `pull`, `scrape`, `commit`, `push`), and capture each step's output in
  `OUT` as the scrape step already does. Add an `EXIT` trap that, when the
  exit status is non-zero, calls one `fail` function. `fail` sends
  `connor_watch: update failed at <STEP>` plus the last 20 lines of `OUT`,
  and touches `.update-failing` only if it isn't already there and the alert
  succeeded. The existing scrape branch then just `exit 1`s and lets the
  trap alert, so a scrape refusal can't post twice. A clean `exit 0` (or
  "lock held") never alerts. The "updates resumed" message stays where it is
  and still fires once, when the marker is removed.
- **Push stranded commits.** After the scrape, and before deciding there's
  "No new data", check `git rev-list --count @{u}..HEAD`. If it's non-zero,
  push (under `STEP=push`) and log "Pushed N earlier unpushed commit(s)".
- **Lock with a stale-lock policy.** `LOCK=.update.lock` (a directory, so
  `mkdir` makes taking it atomic on any POSIX system; macOS has no `flock`).
  Write `$$` and the start time into `$LOCK/pid`. If `mkdir` fails:
  - if the PID in the lock isn't alive (`kill -0` fails) or the pid file is
    missing, the lock is stale (e.g. SIGKILL or a reboot). Log "reclaimed
    stale lock from PID N", remove it and take it.
  - if the PID is alive and the lock is younger than 2 hours, log "another
    run is in progress" and exit 0 without alerting.
  - if the PID is alive and the lock is 2 hours old or more, the run has
    probably hung. Alert once (reusing the marker logic, `STEP=lock`) and
    exit 1. The lock isn't broken automatically, since the other process
    might still push.
  - The `EXIT` trap removes the lock only if this run took it.
- Add `.update.lock/` to `.gitignore` next to `.update-failing`, and make
  `make clean` leave it alone (its comment already explains the same for the
  marker).
- Update the header comment and the README's "Running it from cron" section:
  every failure alerts, how the lock works, and what to do about a hung-run
  alert.

**Files.** `update.sh`, `.gitignore`, `Makefile` (comment only), `README.md`.

**Verify.** There is no automated harness for `update.sh`, and building one
is out of scope. Run this manual matrix in a scratch clone pushing to a
scratch bare repo, with `SLACK_WEBHOOK_URL` pointed at a local listener
(`nc -lk 9999` prints each POST). Record the results in the commit message.

| Scenario | Expected |
|---|---|
| Normal run, no new data | exit 0, no POST |
| `origin` set to a bogus URL (pull fails) | one POST "failed at pull", marker created |
| Run again, still bogus | no POST |
| Remote restored | "updates resumed" POST, marker removed |
| `scrape.py` refuses (e.g. `--season 19001901`) | exactly one POST "failed at scrape" |
| Bare remote made read-only after commit (push fails) | one POST "failed at push"; next run with remote writable pushes the stranded commit |
| `mise` not on PATH | one POST "failed at mise" (payload built without Python) |
| Second run started while the first sleeps (insert `sleep 30` temporarily) | second logs "in progress", exit 0, no POST |
| Lock dir with a dead PID | logs "reclaimed stale lock", runs normally |
| Lock dir with a live PID and a 3 h old timestamp | one "hung" POST, exit 1 |

Also: `git status --porcelain` is empty after a locked run (the lock is
ignored), and `sh -n update.sh` and shellcheck (item 5) are clean.

---

## 3. Don't fail the deploy's Slack step when the secret isn't set

**Rationale.** The README says the deploy posts to Slack "if the
`SLACK_WEBHOOK_URL` repository secret is set". But the `notify` job in
`deploy.yml` always runs `curl ... "$SLACK_WEBHOOK_URL"`. If the secret is
unset, the URL is empty, curl fails, and the run shows red even though the
tests and the deploy succeeded (e.g. on a fork, or after the secret is
removed).

**Change.** Make the first line of the step's `run:` script, before `jq` or
`curl`:
`[ -n "$SLACK_WEBHOOK_URL" ] || { echo "SLACK_WEBHOOK_URL not set; skipping"; exit 0; }`.
Also add `-m 20` to the curl call, as in `update.sh`, so a hung Slack
endpoint can't hold the job.

**Files.** `.github/workflows/deploy.yml`, `tests/test_page.py` (next to
`DeployTest`).

**Verify.**
- New `DeployTest` cases: in the notify step's script, the
  empty-`SLACK_WEBHOOK_URL` guard comes before both `jq` and `curl`, and the
  `curl` line contains `-m 20`.
- Run the step's script by hand with `SLACK_WEBHOOK_URL=` and
  `STATUS=success`. It prints the skip message and exits 0.

---

## 4. Move the page's pure logic into `core.js` and test it

**Rationale.** The README says "The code that draws the page itself isn't
covered by the tests". Part of that inline script in `docs/index.html` is
pure data logic, and that is where off-by-one and tie-breaking bugs would
hide:
- `enrichGames` maps short keys to long ones and derives `completed`,
  `total_points_to_date`, `decided_in` and the null/zero defaults.
- `computeStreaks` decides how missed games affect a streak and which streak
  wins a tie.
- `bestPerPlayer` and the ranking in `renderHistory`.
- The halfway numbers in `renderHalfway`.

**Change.** Every function stays DOM-free and gets all of its inputs as
arguments. No locale formatting moves into `core.js`. Behaviour must not
change.
- Move `TEAMS` and `KEYS` (plain data) into `core.js` with `enrichGames`.
  `enrichGames(games)` keeps **mutating the objects in place**, as it does
  now. The tests pin that down, and switching to copies is out of scope.
- Move `computeStreaks(completed)` unchanged.
- Add `rankRows(rows, bestOnly)`, taken from `renderHistory`. It keeps the
  exact sort,
  `y.pts - x.pts || (y.projected ? 1 : 0) - (x.projected ? 1 : 0)`
  (the projected row goes ahead of an equal total), and applies
  `bestPerPlayer` when `bestOnly` (the projected row is always kept and
  displaces McDavid's older season). It returns rows annotated with `rank`
  and `tied` (competition ranking). `renderHistory` keeps building the HTML
  from them.
- Add `halfwayStats(completed, halfway)`, taken from `renderHalfway`. It
  returns `null` before the halfway game, otherwise
  `{ pts1, gp1, rate1, paceThen, goals1, assists1, diff, second: { games, gp, pts, rate, trend } }`,
  where `trend` is `"up from" | "down from" | "level with" | null`.
  `HALFWAY` is passed in. The date, the badge HTML and the note wording stay
  in the page.
- Add the new names to the `Core` destructuring at the top of the inline
  script and delete the moved code there.

**Files.** `docs/core.js`, `docs/index.html`, new `tests/js/season.test.js`
(Node unit tests of these `core.js` functions; deliberately not named
`page.test.js`, since there are no DOM tests), and the README's "Tests"
section.

**Verify.**
- New Node tests:
  - a missed game in the middle of a streak doesn't break it;
  - equal-length streaks: the earliest wins;
  - a projected row tying a historical season ranks ahead of it, and both
    show as tied with the same rank;
  - best-only mode drops McDavid's 2022–23 season once the projection beats
    153, and keeps it otherwise;
  - `enrichGames` on a missed game (goals 0), an upcoming game (nulls,
    `completed: false`), an OT game, and a game with an unknown team (falls
    back to the abbreviation), checking it mutates in place;
  - `halfwayStats` with fewer than 42 completed (null), with exactly 42 (no
    second-half games), and with a second half where he hasn't played.
- `./run_tests.sh` passes, as does CI's run in several time zones.
- `make preview`: hero, streak cards, halfway card and history toggle look
  and behave the same as on `main`, compared side by side with the live
  site.

---

## 5. Lint the shell scripts and Python in CI

**Rationale.** Most of the operational logic is POSIX sh. A quoting or
`set -e` mistake in `update.sh` only shows up in production cron runs.
shellcheck catches these cheaply. The Python is unlinted too.

**Change.**
- Add a `lint` target to the `Makefile` and make it the single definition of
  linting. Add it to `.PHONY` and to the `help` output, and list it in the
  README's Make targets.
  - `shellcheck -s sh update.sh run_tests.sh dev_server.sh scripts/*.sh`
  - `$(RUFF) check scrape.py prerender.py tests/`. The paths are explicit so
    `.venv/`, `docs/` and `lighthouse-reports/` are never scanned.
    `RUFF` is `uvx ruff@$(RUFF_VERSION)` when `uv` is on PATH, and
    `pipx run ruff==$(RUFF_VERSION)` otherwise. `RUFF_VERSION` is pinned in
    the Makefile to the latest release at implementation time. Use ruff's
    default rule set. No new `pyproject.toml` dependency, since the project
    stays dependency-free.
- In `tests.yml`, add a `lint` step that runs
  `command -v shellcheck >/dev/null || sudo apt-get install -y shellcheck`
  and then `make lint`. `pipx` is on GitHub's Ubuntu runners. This installs
  shellcheck explicitly if the runner image ever drops it, and costs nothing
  when it's there.
- Fix everything both tools report **in the same change**, so the new CI
  step starts green. Only use an inline `# shellcheck disable=SCxxxx` with a
  reason. The known case is `trap "kill $SERVER_PID" EXIT` in
  `dev_server.sh` (SC2064), which expands at definition time on purpose:
  annotate it, don't "fix" the quoting.

**Files.** `Makefile`, `.github/workflows/tests.yml`, `README.md`, and
whichever scripts and Python files the tools flag.

**Verify.**
- `make lint` exits 0 locally, and is the same command CI runs.
- Introducing an unquoted `$1` in a scratch copy of `scripts/build.sh` makes
  `make lint` fail (then revert).
- Push the branch: the Tests workflow passes, including the lint step.

---

## 6. One source of truth for the season

**Rationale.** The README's "Season rollover" step says to change the
`--season` default in `scrape.py`. But "2026–27" is also hard-coded in
`docs/index.html`: the two meta descriptions, the `season-tag`, the projected
history row (`season: "2026–27"`) and the `HISTORY` comment. Missing one at
rollover leaves the page labelling the new projection with last year's
season.

**Change.**
- `scrape.py` writes `"season": "<args.season>"` at the top level of
  `games.json`, next to `"games"`, through `write_games(games, path, season)`.
  `read_old` keeps accepting files without it, and `check_games` is
  unaffected.
- Add `seasonLabel("20262027") -> "2026–27"` to `core.js` and `season_label`
  to `prerender.py`. Both return `null`/`None` for anything that isn't 8
  digits.
- **Fallback when `season` is missing or invalid.** The page leaves the
  static season-tag text as it is and uses that text for the projected row.
  `prerender.py` leaves the season tag and the default meta descriptions
  untouched. Neither ever renders `undefined`.
- When `season` is present, the page sets the season tag and the projected
  row's season from it. `prerender.py` fills the season tag and puts the
  label into the meta and OG descriptions it already rewrites.
- **Backfill:** add `"season": "20262027"` to `docs/games.json` in the same
  commit, so the live site uses the new path immediately rather than waiting
  for the next scrape. Only the new top-level key changes.
- **Halfway / season length:** keep `SEASON_GAMES = 84` / `HALFWAY` in the
  page and `HALFWAY = 42` in `prerender.py`, rather than deriving them from
  `games.length`. Add a test that `len(docs/games.json games) == 84 ==
  2 * prerender.HALFWAY`, and that the page still says
  `const SEASON_GAMES = 84;`. Rollover then fails loudly if the league
  changes the schedule length.
- README: the rollover note says only the `--season` default needs
  changing.

**Files.** `scrape.py`, `prerender.py`, `docs/index.html`, `docs/core.js`,
`docs/games.json` (one key), `tests/test_scrape.py`,
`tests/test_prerender.py`, `tests/test_page.py`, `tests/js/core.test.js`,
`README.md`.

**Verify.**
- Tests:
  - `write_games` output includes `season`;
  - `read_old` accepts a file without it;
  - `season_label` and `seasonLabel` agree on `"20262027"` and reject
    `"2026"`;
  - `prerender.render` fills the season tag when given a season and leaves
    it untouched without one;
  - the halfway/length consistency test above;
  - `test_real_page_still_matches` still passes.
- `grep -n "2026–27" docs/index.html` matches only the static fallback text
  (the season tag, the meta defaults and the comment).
- `make preview` shows "2026–27" in the tag and in the projected history row.
  With `season` removed from the temporary copy's `games.json`, it still
  shows it (fallback).

---

## 7. Check that `prerender.py` and the page agree

**Rationale.** `prerender.py` re-implements the projection formula and the
hero-note string from the page's `main()`. The comments say "keep these in
step", but no test checks that they are. If they drift, the first paint
shows one number or sentence that the script then replaces (a visible flash),
and link previews disagree with the page.

**Change (one mechanism: `Core.heroNote` plus a shared fixture, no
Python→Node calls).**
- Move the hero-note string out of `main()` in `index.html` into
  `Core.heroNote({ points, gp, missed, remaining, total })`, a pure function
  returning the exact text. `main()` calls it. `prerender.py` keeps its own
  Python implementation.
- Add `tests/fixtures/prerender_cases.json`: a list of cases, each with the
  inputs `{ points, gp, missed, remaining, total, goals, assists }` and the
  exact expected `projected` (int), `hero_note`, `description` and `og_title`
  strings. Cases:
  - a projection landing on exactly x.5, to check that halves round up in
    both languages;
  - 1 point in 1 game (singulars);
  - missed games (the ", missed N" clause);
  - 0 remaining (season over);
  - a typical mid-season line.
- Python: `tests/test_prerender.py` builds a `games` list from each case,
  then checks `summarize` against `projected` and `render` against the
  `hero_note`, description and OG-title strings exactly. It never needs Node.
- Node: `tests/js/core.test.js` checks `Core.heroNote` against `hero_note`,
  and `Math.round(Core.project(...))` and `projectSplit(...).pts` against
  `projected`, all as exact strings and values. `toFixed(2)` and Python's
  `:.2f` must match byte for byte (including the `·` separator).

**Files.** `docs/core.js`, `docs/index.html`,
`tests/fixtures/prerender_cases.json` (new), `tests/test_prerender.py`,
`tests/js/core.test.js`.

**Verify.**
- Both suites read the same fixture and pass.
- Changing the `·` separator, or `per game` → `/game`, in only one
  implementation makes that suite fail.

---

## 8. Validate API-sourced fields before writing, and optionally escape them in the page

**Rationale.** The page builds HTML with template strings and `innerHTML`.
Several of the values come from the NHL API through `games.json`:
`opponent_abbrev`, `opponent_full` (which falls back to the raw abbreviation
for an unknown team), `date` and `toi`. They go into the next-game card,
strip `title` attributes, `<option>` text, the game log and `logoPicture`'s
`src`/`alt`. The pipeline is trusted, so this is hardening, not an active
hole. Still, an unexpected API value would break the markup, and nothing
checks these fields' shape. Bad upstream data should be **rejected loudly,
not silently fixed**.

**Change.**
- Add `validate_games(games) -> list[str]` to `scrape.py`, with one reason
  per bad field (capped, e.g. the first 5 plus "and N more").
  `check_games` adds these to its `always` list (refused even with
  `--force`). The rules are conditional on what each game is:
  - every game: `id` int; `date` matches `^\d{4}-\d{2}-\d{2}$`; `start`
    matches `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z$`; `oppon` matches
    `^[A-Z]{3}$`; `home` and `played` are bools; `tentative` is `True` when
    present.
  - completed (has `edm_score`): `edm_score` and `opp_score` are
    non-negative ints; `ot` in `{"OT", "SO"}` when present.
  - played: `g`, `a`, `sog` non-negative ints, `+/-` int; `toi` matches
    `^\d{1,2}:\d{2}$` when present; `ppp` non-negative int when present.
  - upcoming: no score or stat keys.
- Optional defense in depth: add `Core.esc()` (escapes `& < > " '`) and use
  it **only** where API-derived values are put into HTML strings or
  attributes. Paths that already use `textContent` don't need it. It
  complements validation and doesn't replace it.

**Files.** `scrape.py`, `tests/test_scrape.py`. Optionally `docs/core.js`,
`docs/index.html` and `tests/js/text.test.js`.

**Verify.**
- New tests:
  - `validate_games` refuses `oppon: "E<D"`, `toi: "x"`, `ot: "2OT"`, and an
    upcoming game with `g`;
  - `check_games` puts those reasons in `always`;
  - a missed completed game (scores, no stats) and an upcoming game (no
    scores) are accepted.
- The current data passes:
  `python3 -c "import json, scrape; print(scrape.validate_games(json.load(open('docs/games.json'))['games']))"`
  prints `[]`.
- If `esc()` is added, `esc('<a href="x">&\'')` returns the fully escaped
  string.

---

## 9. Small cleanups

Each is low-risk. They can go in one commit, except where "Ordering and
dependencies" says otherwise.

- **9a. Duplicate date formatter.** `fmtDate` in `docs/index.html`
  re-implements the per-options `Intl.DateTimeFormat` cache that
  `Core.fmtDay` already provides. Replace its body with
  ``fmtDay(new Date(`${iso}T12:00:00`), opts)`` and drop `dateFormats`.
  *Files:* `docs/index.html`. *Verify:* `make preview`. Dates in the log,
  strip titles, tooltip and halfway card look as before.
- **9b. `dev_server.sh` on Linux, and localhost binding.** `dev_server.sh`
  calls macOS's `open` unconditionally. Use `open`, else `xdg-open`, else
  just print the URL, and keep serving in every case. Start both servers
  with `--bind 127.0.0.1` so they aren't exposed on the LAN (also
  `scripts/preview.sh`). Keep `trap "kill $SERVER_PID" EXIT` exactly as it
  is: its definition-time expansion is intended (see item 5's SC2064
  annotation). *Files:* `dev_server.sh`, `scripts/preview.sh`. *Verify:*
  `./dev_server.sh` still opens the page on macOS, and
  `lsof -iTCP:9297 -sTCP:LISTEN` shows only 127.0.0.1. With `open` and
  `xdg-open` shadowed off PATH, it still serves and prints the URL.
- **9c. Network retries in `scrape.py`.** `fetch_json` makes one attempt
  with a 30 s timeout, so one flaky request fails the whole hourly run (and,
  with item 2, alerts). Retry up to 3 attempts in total, sleeping 2 s and
  then 5 s, on:
  - `urllib.error.HTTPError` with `code >= 500` or `code == 429`;
  - other `urllib.error.URLError` (not an `HTTPError`; connection refused,
    DNS);
  - `TimeoutError` / `socket.timeout`.

  Don't retry any other 4xx `HTTPError`, or JSON decode errors. Re-raise the
  last exception afterwards. Item 1's `BoxscoreUnavailable` then wraps the
  final failure. *Files:* `scrape.py`, `tests/test_scrape.py`. *Verify:*
  with `urlopen` and `time.sleep` patched, a 503 then success returns the
  data after 2 calls, a 404 raises after 1 call, and a persistent timeout
  raises after 3 calls.
- **9d. `run_tests.sh` time zones.** CI runs the JS tests in five time
  zones, but `run_tests.sh` uses only the local one. Move the list into
  `tests/js/timezones.txt` (one per line), and have both `tests.yml` and an
  opt-in `ALL_TZ=1 ./run_tests.sh` loop over that file, so the lists can't
  drift. *Files:* `tests/js/timezones.txt` (new), `run_tests.sh`,
  `.github/workflows/tests.yml`, `README.md`. *Verify:*
  `ALL_TZ=1 ./run_tests.sh` prints the same five `== TZ=` headers that CI
  prints, and passes.

---

## Rejected feedback

- **Item 2: alert when a stale lock is reclaimed.** Only partly taken. A
  stale lock reclaimed from a dead PID is logged, not alerted. Reclaiming it
  is safe and self-healing, and an alert would only add noise after a
  reboot. The case that needs a human, a live process holding the lock for
  2 h or more (a hung run), does alert.
- **Item 2: an automated test harness for `update.sh`.** Not added, which
  matches the critique's own fallback. Faking git remotes, mise, uv and Slack
  in a test harness would add more code than the script itself. Item 2
  instead gives a manual scenario matrix whose results go in the commit
  message.
- **Item 6: deriving the halfway mark from `games.length / 2`.** Dropped in
  favour of the critique's simpler option: keep the constants and add a
  consistency test.
- **Item 1: the critique's description of `main()`'s pending message.** It
  quotes the message as "`{len(pending)} game(s) ... game log hasn't caught
  up yet`". The actual code prints one line per pending game ("is final but
  not in the game log yet; left as upcoming"). The point itself (distinguish
  the causes) is taken. The plan uses the real per-game wording.
