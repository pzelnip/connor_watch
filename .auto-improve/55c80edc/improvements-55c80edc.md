# Improvement plan (55c80edc)

Baseline when this was written: `./run_tests.sh` passes (91 Python tests;
47 JavaScript tests, 46 pass and 1 is skipped in the local time zone). The
previous run (decddfd5) carried out all nine of its items. This plan doesn't
repeat them. It builds on what they left: the unattended update path, the
scraper's failure handling, and the docs that drifted.

This is the second version. It takes in `critique-55c80edc.md`. Points that
weren't taken are listed under "Rejected feedback" at the end.

## Ordering and dependencies

Do the items in this order, one after the other:

**1 → 2 → 7 → 3 → 6 → 4 → 5**

- **1, 2 and 7 all edit `scrape.py` and `tests/test_scrape.py`.** Items 2
  and 7 both reorder `main()`. Item 7 comes after 2, so `main()`'s final order
  is written once, in item 7 (see there). Item 2 only moves `read_old`
  ahead of `build_games`.
- **3 before 6.** Item 6 makes CI run `run_tests.sh`, which then runs item
  3's new `tests/test_update_sh.py`. Item 6's checks must include that
  file. Item 3 doesn't depend on 1, 2 or 7: it fakes the scrape step.
- **Four items edit `README.md`: 3, 4, 6 and 7.** Since they're done in
  sequence, they won't conflict. Item 4 comes after the rest so it describes
  the final behaviour of 1, 2 and 7.
- **5** is independent and can go anywhere. It's last because it matters
  least.

---

## 1. Retry and classify mid-response network failures in `fetch_json`

**Rationale.** `_retryable` (`scrape.py:73-79`) only retries `HTTPError`
(5xx/429), `URLError`, `TimeoutError` and `socket.timeout`. urllib wraps
connection errors raised while *sending* the request in `URLError`. But
errors raised while *reading the body* (`json.load(resp)`) come through
unwrapped:

- `ConnectionResetError` and other `OSError`s that aren't `URLError`. Checked:
  `issubclass(ConnectionResetError, urllib.error.URLError)` is `False`. These
  aren't retried today.
- `http.client.IncompleteRead` and `http.client.BadStatusLine`, which aren't
  `OSError`s at all. They aren't retried. Worse, `fetch_boxscore_stats` only
  catches `(OSError, json.JSONDecodeError)`, so a truncated box score doesn't
  become `BoxscoreUnavailable`. It escapes `build_games` and fails the whole
  run, and `update.sh` sends an alert for one dropped connection.
  (`RemoteDisconnected` is both a `ConnectionResetError` and a
  `BadStatusLine`.)

**Change.**
- Add a module constant
  `TRANSIENT_HTTP = (http.client.IncompleteRead, http.client.BadStatusLine)`.
  This deliberately leaves out the rest of `http.client.HTTPException`:
  `InvalidURL` and similar errors are permanent, and retrying them would only
  add the 2 s and 5 s sleeps.
- Rewrite `_retryable` in this order. **The order matters.**
  1. `if isinstance(e, urllib.error.HTTPError): return e.code >= 500 or
     e.code == 429`. This has to come first and return in both cases.
     `HTTPError` is an `OSError`, so a 404 must not fall through to the next
     rule.
  2. `return isinstance(e, (OSError, *TRANSIENT_HTTP))`. `OSError` covers
     `URLError`, `TimeoutError`/`socket.timeout` and connection resets.
  `json.JSONDecodeError` is a `ValueError`, so it stays non-retryable.
- In `fetch_boxscore_stats`, catch
  `(OSError, *TRANSIENT_HTTP, json.JSONDecodeError)` and raise
  `BoxscoreUnavailable` from it.
- Update both docstrings so they name these error types.

**Files.** `scrape.py`, `tests/test_scrape.py`.

**Verify.**
- Extend `FetchJsonTest.fetch()` (`tests/test_scrape.py:251-271`). Today an
  exception in `effects` means `urlopen` itself raises, and anything else
  becomes an `io.BytesIO` body. That can't express "the response came back
  but reading it failed". Add a small `ReadFails(exc)` marker class. For it,
  `response()` returns a fake response object with `__enter__` (returns
  itself), `__exit__`, and a `read()` that raises `exc`. Also widen the
  helper's `except (OSError, ValueError)` to include
  `http.client.HTTPException`, so a non-retried one is returned rather than
  escaping.
- New cases:
  - `ReadFails(ConnectionResetError())` then a good body: the result comes
    back, there are 2 `urlopen` calls and one sleep of 2.
  - The same with `ReadFails(http.client.IncompleteRead(b""))`.
  - `http.client.InvalidURL("x")` raised by `urlopen`: re-raised after one
    call, with no sleeps.
  - Three `ReadFails(ConnectionResetError())`: the last one is re-raised
    after 3 calls, with sleeps `[2, 5]`.
- Keep the existing 404 and `JSONDecodeError` "no retry" tests. The 404 test
  guards the ordering trap above.
- New `FetchBoxscoreStatsTest` case: with `fetch_json` patched to raise
  `http.client.IncompleteRead(b"")`, `fetch_boxscore_stats` raises
  `BoxscoreUnavailable`.
- Close any `HTTPError`s the tests create, as commit 92d316a does, so there
  are no `ResourceWarning`s in the test output.
- `./run_tests.sh` and `make lint` pass.

---

## 2. Keep a game already recorded as missed when its box score can't be fetched

**Rationale.** `build_games` fetches the box score for every final game
that's missing from his game log, on every hourly run
(`scrape.py:156-161`). For a game he missed, that's forever: it's never in
his log. Since decddfd5's item 1, a `BoxscoreUnavailable` leaves the game as
upcoming. For a game that the old file already records as completed,
`check_games` then reports "completed game missing" (`scrape.py:362-368`),
so the run is refused and alerts. Each missed game is another hourly chance
of that false alarm. Ten missed games, ten chances.

The first version of this item skipped the box score entirely for these
games. The critique pointed out that this also gives up the box score's job
as the fallback that corrects a wrong "missed" record while the game log
lags. So this version still fetches the box score. When the fetch *fails*,
it falls back to the old file's verdict instead of leaving the game as
upcoming. This removes the false alarms and keeps the correction path. It
doesn't save any requests (see "Rejected feedback").

**Change.**
- In `main()`, call `read_old` before `build_games` (it's currently called
  after). Item 7 then settles where the fetches go.
- Add a helper `known_missed(old, old_problem)` that returns the set of
  ids of old games that are:
  - completed (`edm_score` present),
  - `played` is `False`,
  - not `tentative`,
  - and have an `int` id (games with no id are skipped).

  It returns an empty set unless the old file is usable for comparison in
  the same sense `check_games` uses: `old_problem is None and len(old) >=
  MIN_GAMES`.
- Give `build_games` a `known_missed=frozenset()` parameter. `main()` passes
  `known_missed(old, old_problem)`.
- In `build_games`, when `boxscore(...)` raises `BoxscoreUnavailable` for a
  game whose id is in `known_missed`, treat it as "box score loaded, he isn't
  in it": `s = None`, *not* unavailable. **Also skip the `LOG_LAG` check for
  this path explicitly** (for example with a `kept_missed` flag checked in
  the `elif final and s is None` branch). The old file's verdict is final,
  and a hand-edited file or clock skew shouldn't send the game back to
  `pending`. The game is written as missed, with its scores from the current
  schedule, so a score correction still shows up.
- A successful box score is used exactly as now. If it shows he played, the
  game becomes tentative-played, and the game log wins once it has the game.
  If the fetch fails for a game *not* in `known_missed`, it's left as
  upcoming, as now.
- Return the kept games as a fourth list, or as pending entries with reason
  `"box score unavailable, kept as missed"`. Prefer the pending reason,
  because it keeps the return shape. In that case they must *not* be counted
  as upcoming: add them to `pending` for logging only, after `final` has been
  decided. `main()` prints "`<date> vs <opp>`: box score couldn't be fetched
  (`<error>`); kept as missed, as before".
- Update the docstring of `build_games` and the module docstring.

**Files.** `scrape.py`, `tests/test_scrape.py`.

**Verify.**
- **`BuildGamesTest`**, using the existing `build()`/`FakeBoxscore` helpers:
  - A final game more than `LOG_LAG` old, not in the log, with its id in
    `known_missed` and in `FakeBoxscore(unavailable=...)`. The game comes
    out `played: false` with `edm_score`/`opp_score`. Its pending reason is
    "kept as missed", and `_summary` doesn't count it as upcoming.
  - The same, but starting 1 hour before `NOW`: still written as missed
    (the `LOG_LAG` bypass).
  - The id in `known_missed`, and the game *is* in the log: `played: true`
    with the log's stats, and the box score isn't called (the log wins).
  - The id in `known_missed`, and `FakeBoxscore(stats={id: line})`:
    `played: true, tentative: true` (the correction path).
  - Not in `known_missed` and unavailable: still left as upcoming (the
    existing test covers this; keep it).
- **`known_missed` helper**, tested directly:
  - an old file with a missed game, a played game, a tentative game, an
    upcoming game and a missed game with no id: only the first id comes
    back.
  - `old_problem` set: an empty set.
  - fewer than `MIN_GAMES` old games: an empty set.
- **`MainTest`.** Patching `scrape.fetch_boxscore_stats` won't work: it's
  bound as `build_games`' default argument (`scrape.py:126`), and `main()`
  doesn't pass it. Use `FakeApi` instead (`box=None` makes box scores
  fail). Fixture:
  1. `setUp` already writes a 40-completed season to `self.path`.
  2. Load that file, make game index 5 a missed game (`played: false`,
     delete `g`, `a`, `sog`, `+/-`, `toi`, `ppp`, keep the scores), and
     write it back with `scrape.write_games(games, self.path, "20262027")`.
     Set `self.original` from it.
  3. Build `schedule, log = api_season()` and remove `log[5]`, so the log
     omits that game.

  Cases:
  - `FakeApi(schedule, log, box=None)`: exit 0, and game 5 in the written
    file is `played: false` with `edm_score`. Before this change, the same
    setup is refused with "completed game missing". Run the test once
    against the unchanged code to confirm that.
  - `FakeApi(schedule, api_season()[1], box=None)`, a log that includes game
    5: exit 0, and game 5 is `played: true` (the log wins).
- Existing tests pass unchanged, since `known_missed` defaults to empty.
- `./run_tests.sh` and `make lint` pass.

---

## 7. Take the scraper's default season from `games.json`, not a literal

(Numbered 7 to keep the first version's numbering; it is done third.)

**Rationale.** `scrape.py`'s `--season` defaults to the literal
`"20262027"` (`scrape.py:423`). decddfd5 made `games.json`'s `season` field
the source of truth for the page and `prerender.py`, but the scraper still
has its own copy. Rolling over to a new season needs a code change and
commit on top of the one-off `--force` run. The two copies can also
disagree. If someone runs `scrape.py --season 20272028` by hand without
changing the code, the next hourly run quietly goes back to the literal and
gets refused with "completed game missing", which doesn't explain itself.

**Design decisions** (each one answers a point in the critique):
- **Where the season comes from, in order:**
  1. `--season`, if given.
  2. Otherwise the `season` in the existing `--out` file.
  3. Otherwise (a missing or unreadable file, or one with no season or a
     bad one): the committed constant `FALLBACK_SEASON = "20262027"`, with a
     warning on stderr naming the reason.

  The fallback keeps the unattended path self-starting: a fresh clone, a
  deleted or corrupt `games.json`, or an old file with no `season` still
  runs. The constant only matters in that case, so a normal rollover no
  longer needs a code change. Update the constant from time to time, as a
  convenience.
- **Validation.** A `valid_season(s)` helper checks for 8 digits whose
  second year is the first plus 1. An explicit `--season` that fails it is
  an argparse error (`ap.error`, exit 2) before anything is fetched. A
  file's season that fails it falls through to the fallback, with a
  warning.
- **`read_season(path)`** returns `(season, problem)`. It reads the JSON
  itself, so a file with a valid `season` but malformed `games` still gives
  its season. `problem` describes what actually went wrong: "it is missing",
  "it doesn't parse (...)", "it is not an object", "it has no season",
  "its season '2027' is not YYYYYYYY with consecutive years". `read_old`
  and its tests are unchanged. The warning reads "can't read the season
  from <path>: <problem>; using <FALLBACK_SEASON>".
- **Season checks** go in a new `check_season(new, old)`, called from
  `main()`. `check_games`' signature doesn't change. It returns
  `(always, overridable)` like `check_games`, and `main()` merges the two:
  - `old` is None (the old file has no usable season): no reasons.
  - `new == old`: no reasons.
  - `new < old`: **always** refused, "season goes backwards: 20262027 ->
    20252026". This means a typo plus `--force` can't move the file to an
    earlier season.
  - `new > old`: overridable, "season changed: 20262027 -> 20272028". With
    the defaulting above, a different season can only come from an
    explicit `--season`, so a default can't trigger this by accident.
    `--force` is still needed, after the reasons have been checked.

  A mistyped *later* season (e.g. `20282029`) with `--force` is still
  possible. The schedule fetch for a season that hasn't been published
  returns too few games, which is refused even with `--force` ("too few
  games"), so in practice that typo can't be written either. A test pins
  this down.
- **`main()`'s order after items 2 and 7:** parse args → `read_old(out)`
  and `read_season(out)` → choose the season → fetch the game log and
  schedule for it → `build_games(..., known_missed=known_missed(old,
  old_problem))` → `check_games` + `check_season` → write.

**Change.** Implement the above in `scrape.py`. Update the module docstring
(usage line, and where the season comes from) and the `--season` help text.

`README.md`, "Season rollover":
- Replace "change the `--season` default in `scrape.py`" with: run
  `./update.sh --season 20272028` once and read the refusal reasons ("season
  changed" and last season's completed games). Once they're what you
  expect, run it again with `--force`. After that, runs read the season from
  `games.json`.
- Say that if the rollover run doesn't write (a reason refused even with
  `--force`, such as too few games before the schedule is published), later
  runs keep using the old season.
- Add a "missing or corrupt `games.json`" note: the scraper falls back to
  `FALLBACK_SEASON` with a warning. The guard still refuses the write (old
  file unusable) until someone runs it with `--force`.

**Files.** `scrape.py`, `tests/test_scrape.py`, `README.md`.

**Verify.**
- **`ReadSeasonTest`** (new), with temp files: missing, not JSON, a JSON
  list, an object with no `season`, `season: "2027"`,
  `season: "20262028"` (not consecutive), a valid season with
  `games: "nope"` (season still returned), and a valid file.
- **`ValidSeasonTest`** (new), or cases in `ReadSeasonTest`:
  `"20262027"` is valid. `"2026-27"`, `"20262026"`, `20262027` (an int) and
  `None` aren't.
- **`CheckSeasonTest`** (new): the four cases above, each going into the
  right list.
- **`MainTest`:**
  - Make `setUp` pass `--season 20262027` explicitly, so it doesn't depend
    on the fallback. Check that `test_empty_schedule`, `test_normal_update`
    and `test_unreadable_old_file_with_force_and_short_schedule` still pass.
    The last one now also hits the fallback warning, so assert on it there.
  - Record the URLs fetched (wrap `FakeApi` so it appends each URL to a
    list). With no `--season` and the `setUp` file (season `20262027`),
    both the log and schedule URLs contain `20262027`.
  - The old file's `season` changed by hand to `20252026`, no `--season`:
    the URLs contain `20252026` (the file wins over the constant).
  - No old file, no `--season`: the URLs contain `FALLBACK_SEASON`, and
    stderr has "can't read the season from".
  - `--season 2027`: exit 2, nothing fetched (the URL list is empty).
  - `--season 20272028` (`FakeApi` serving a full schedule): refused, with
    "season changed" among the reasons. With `--force` it's written, and
    the file's `season` is `20272028`.
  - `--season 20252026 --force`: refused with "season goes backwards",
    file unchanged.
  - `--season 20282029 --force` with `FakeApi([], [])`: refused with "too
    few games".
- `./run_tests.sh` and `make lint` pass.

---

## 3. Automated tests for `update.sh`, after settling two alert behaviours

**Rationale.** `update.sh` is the only thing that runs unattended, and its
logic is intricate: the lock with its stale-lock policy, the alert-once
marker, stranded-commit pushes, the single `EXIT`-trap alert path, and a
hand-written JSON encoder (`json_string`). decddfd5 checked it with a manual
matrix recorded only in a commit message.

**This reverses an earlier decision, on purpose.** decddfd5's plan rejected
a harness as more code than the script itself. That was before the lock,
marker and trap logic existed. Now it does, and it has already been checked
once by hand and found to work. Without tests, any later edit, including a
shellcheck fix, can quietly break the outage alerts, and nothing would
notice until an outage went unreported. To keep the cost down, the harness
is table-driven around one shared fixture, not ten separate setups.

### 3a. Decide the two unclear behaviours first (one commit, in `update.sh`)

The tests should check intended behaviour, not freeze whatever happens
today. Two cases need a decision:

- **"Updates resumed" fires before the stranded-commit push.** Today the
  marker check (`update.sh:133-136`) runs right after the scrape and
  *before* the stranded push (`update.sh:138-146`). If the previous outage
  was a push failure and the stranded push fails again, one run posts
  "updates resumed", removes the marker, and then posts "failed at push".
  That's two contradictory messages, and a fresh outage alert for the same
  outage.
  **Decision:** move the "resumed" block into a `resumed()` function. Call
  it just before each successful exit: after "No new data", and after
  "Pushed update". So it only fires once pull, scrape and every push have
  succeeded.
- **A failed "resumed" post isn't retried.** `alert ... || true; rm -f
  "$MARKER"` removes the marker whatever happens.
  **Decision: keep this behaviour, and document it** (see "Rejected
  feedback" for why it isn't retried). Fix the README's "if the post fails,
  the next run tries again" so it says this applies to the failure alert
  only. Add a line to the header comment in `update.sh`.

### 3b. The harness (`tests/test_update_sh.py`)

Standard library only, `unittest`.

**Shared fixture.** `setUpClass` builds a *template* once: a bare repo
`origin.git` with one commit holding a copy of `update.sh` and a
`docs/games.json`. Each test then makes a fresh temp directory, `git
clone`s the template's bare repo into its own `origin.git` (`git clone
--bare`) and clones that into `work/`. It sets `user.name`/`user.email`
locally. Each test gets its own origin, so a push in one test can't leak
into another.

**Fake tools** in `bin/`, put first on `PATH`. Each is a small `/bin/sh`
script written by the fixture.
- `mise`: `mise which python` prints `/usr/bin/true` (only echoed, never
  run). `mise --version` prints `mise fake`. If `FAKE_MISE=fail`, `mise
  which python` prints an error and exits 1.
- `uv`, dispatching on its arguments:
  - `uv --version`: prints `uv fake`.
  - `uv run --quiet python --version`: prints `Python fake`. This step is
    only echoed by `update.sh`, so no real interpreter is needed.
  - `uv run --quiet scrape.py [args]`: depends on `FAKE_SCRAPE`. `same`
    exits 0 without touching anything. `change` appends a line to
    `docs/games.json` and exits 0. `fail` prints `$FAKE_SCRAPE_MSG` and
    exits 1.
  - Anything else: prints the arguments and exits 99, so a change in how
    `update.sh` calls uv shows up as a test failure.
- `curl`: finds the argument after `--data`, appends it as one line to
  `$FAKE_CURL_LOG`, and exits `${FAKE_CURL_STATUS:-0}`.
- Real `git`, `sh`, `date`, `mkdir` and so on come from the rest of `PATH`.

**Run helper.** `run(env=..., times=1)` runs `/bin/sh work/update.sh`
`times` times, each with a 60 s timeout and
`SLACK_WEBHOOK_URL=http://example.invalid` (nothing is sent: curl is fake).
It returns the exit codes, the output, and the posts **parsed with
`json.loads`**. Every post must parse and be a `{"text": ...}` object, or
the test fails. This checks `json_string` on every scenario.

**Scenarios.** One table, each row a `subTest`.

| # | Setup | Expected |
|---|---|---|
| 1 | `FAKE_SCRAPE=change` | exit 0. Origin has one new commit, touching only `docs/games.json`. No posts. |
| 2 | `FAKE_SCRAPE=fail`, with `FAKE_SCRAPE_MSG` containing `"`, `\`, a tab, a newline and `\x01`; run twice | Both runs exit 1. Exactly one post: it parses, its text contains "update failed at scrape" and the message with the tab and `\x01` removed and the quote, backslash and newline kept. `.update-failing` exists. |
| 3 | `FAKE_SCRAPE=fail`, `FAKE_CURL_STATUS=22` | exit 1. No `.update-failing`, so the next run tries again. |
| 4 | `.update-failing` present, `FAKE_SCRAPE=same` | exit 0. One post, "updates resumed". The marker is gone. |
| 5 | `.update-failing` present, `FAKE_CURL_STATUS=22`, `FAKE_SCRAPE=same` | exit 0. The marker is gone (best-effort "resumed", see 3a). |
| 6 | `FAKE_MISE=fail` | exit 1. One post naming "mise". |
| 7 | origin path renamed away, so the pull fails | exit 1. One post naming "pull". |
| 8 | `work/.git/hooks/pre-commit` exits 1, `FAKE_SCRAPE=change` | exit 1. One post naming "commit". |
| 9 | `origin.git/hooks/pre-receive` exits 1, `FAKE_SCRAPE=change` | exit 1. One post naming "push". The local commit is kept. |
| 10 | After 9: remove the hook, run with `FAKE_SCRAPE=same` | exit 0. "Pushed 1 earlier unpushed commit(s)". Origin has the commit. One post, "updates resumed". |
| 11 | `.update-failing` present, an unpushed commit, and the pre-receive hook still failing, `FAKE_SCRAPE=same` | exit 1. **No posts**: no "resumed", and no second failure alert, since the marker is still there. The marker is kept. This is the combined case from 3a, and it fails before 3a's change. |
| 12 | `.update.lock/pid` holds the test process's own PID and the current epoch | exit 0. "another run is in progress". The lock is still there. No posts. |
| 13 | `.update.lock/pid` holds a dead PID | exit 0. "reclaimed stale lock". The lock is gone afterwards. |
| 14 | `.update.lock/pid` holds the test's own PID and an epoch 3 hours ago | exit 1. One post naming "lock". The lock is still there. |

For row 13, get the dead PID by starting `sh -c 'exit 0'`, waiting for it,
and checking that `os.kill(pid, 0)` raises `ProcessLookupError`. If it
doesn't (the PID was reused), `skipTest`. Rows 12 and 14 use `os.getpid()`,
which is certain to be alive.

The whole class is skipped (`unittest.skipUnless`) if `git` or `/bin/sh`
is missing, so `run_tests.sh` still works on a bare machine.

**Files.**
- `update.sh` (3a only: the `resumed()` move and a header comment line).
- `tests/test_update_sh.py` (new).
- `README.md`: fix the "next run tries again" sentence, say "updates
  resumed" is sent once everything has succeeded, best-effort; and add one
  line in "Tests" saying the Python tests also cover `update.sh`, using fake
  `mise`/`uv`/`curl`.

**Verify.**
- Commit 3a's `update.sh` change first, with row 11 written. Row 11 fails
  on the old ordering and passes on the new one. Say so in the commit
  message.
- `./run_tests.sh` passes locally (macOS `/bin/sh` is bash in POSIX mode).
  CI uses dash as `/bin/sh` on Ubuntu: if dash is installed locally, also
  run `PATH=... dash update.sh` through the harness by making the shell an
  env override (`UPDATE_SH_SHELL`). Otherwise CI is the first dash run.
  Note which in the implementation notes.
- Mutation checks by hand, not committed: delete `touch "$MARKER"` in
  `fail()`, and check rows 2 and 11 fail. Make `on_exit` skip `fail`, and
  check rows 2 and 6–9 fail. Break `json_string`'s quote escaping, and check
  row 2 fails to parse.
- Measure the file's run time and record it in the commit message. If it's
  over about 20 s, move the shared work into `setUpClass` before cutting
  scenarios.
- `make lint` passes (ruff covers `tests/`, shellcheck covers `update.sh`).

---

## 6. Have CI run the tests through `run_tests.sh`

**Rationale.** `.github/workflows/tests.yml` repeats `run_tests.sh`'s logic:
the `unittest discover` command line and the time-zone loop over
`tests/js/timezones.txt` (`run_tests.sh:10-20` vs `tests.yml:40-49`).
decddfd5's item 9d shared the time-zone *list*, but there are still two
copies of the loop. If one changes, local and CI runs drift apart. CI can't
just call `run_tests.sh` today, because it skips the JavaScript tests with a
warning when Node is missing, and in CI that must fail instead.

**Change.**
- `run_tests.sh`:
  - Use `NODE=${NODE:-node}` for every Node call. This lets a test point it
    at a path that doesn't exist, which is portable, unlike trimming `PATH`
    when some systems have `/usr/bin/node`.
  - If `REQUIRE_NODE` is set and `"$NODE" --version` fails, print the same
    message and `exit 1` instead of skipping.
  - Update the header comment to document `REQUIRE_NODE=1` and `NODE`
    next to `ALL_TZ`.
- `tests.yml`: replace the "Python tests" and "JavaScript tests in several
  time zones" steps with one step,
  `ALL_TZ=1 REQUIRE_NODE=1 ./run_tests.sh`. Update the comment that points
  at `tests/js/timezones.txt`.
- `README.md` "Tests": one line on `REQUIRE_NODE=1`.
- Add a new `TestsWorkflowTest` in `tests/test_page.py`, next to
  `DeployTest` (which reads `deploy.yml` and `build.sh`, not `tests.yml`).
  It asserts that `tests.yml` runs `./run_tests.sh` with `ALL_TZ=1` and
  `REQUIRE_NODE=1`, so the two runners can't drift apart again unnoticed.

**Files.** `run_tests.sh`, `.github/workflows/tests.yml`, `README.md`,
`tests/test_page.py`.

**Verify.**
- `ALL_TZ=1 REQUIRE_NODE=1 ./run_tests.sh` passes locally, and runs
  `tests/test_update_sh.py` (item 3) among the Python tests.
- `NODE=/nonexistent ./run_tests.sh` exits 0 with the skip message.
  `NODE=/nonexistent REQUIRE_NODE=1 ./run_tests.sh` exits 1 after the
  Python tests.
- `make lint` (shellcheck) passes.
- The workflow itself is only checked on the next push. Nothing is pushed
  in this run. Say so in the implementation notes.

---

## 4. Bring the README's "guard against bad data" section up to date

**Rationale.** decddfd5 added field validation (`validate_games`, refused
even with `--force`), retries in `fetch_json`, and the "box score
unavailable, left as upcoming" behaviour. Items 1, 2 and 7 add more. The
README's list of what's refused doesn't mention validation. "Updating the
data" says nothing about retries or games left as upcoming. Someone reading
a refusal like "invalid oppon in game 12 ..." or the "left as upcoming" log
line has nothing in the README to explain it.

**Change.** In `README.md`:
- Under "Refused even with `--force`", add:
  - "a game field that isn't shaped as expected (e.g. an opponent that isn't
    three capital letters, a negative score, stats on a game he didn't
    play). The first five such fields are listed, followed by a count of
    the rest."
  - "a season earlier than the one in the file" (item 7).
- Under "Refused unless `--force`", add "a different (later) season than
  the one in the file" (item 7).
- After the guard list, add a short paragraph:
  - Requests are retried twice (after 2 s and 5 s) on network failures and
    timeouts, server errors and rate limiting.
  - A final game whose box score still can't be fetched or decoded is left
    as upcoming, and the log says so. If the file already recorded it as
    missed, it's kept as missed (item 2).
  - A box score that loads but isn't shaped as expected fails the run
    loudly, rather than being read as "didn't dress".
- Check every other claim in the section against `scrape.py` as it stands
  after items 1, 2 and 7, and fix any that are wrong.

**Files.** `README.md`.

**Verify.** Read each sentence against the code. Every reason string that
`check_games`, `validate_games` and `check_season` can produce should match
an entry in the list, either exactly or as a clearly named category.
`./run_tests.sh` passes.

---

## 5. Format the footer's dates like the rest of the page

**Rationale.** The footer's "Last game: 2026-12-08 vs ..." and "Missed the
Oilers' most recent game (2026-12-08 ...)" put the raw ISO date from
`games.json` into the text (`docs/index.html:1346` and `1349`). Everywhere
else (the streak card, halfway card, game log, strip and chart) formats
dates with `fmtDate(..., { month: "short", day: "numeric" })`
(`docs/index.html:1110-1112`) in the viewer's locale. The footer is the one
place that doesn't.

**Change.** In `main()` in `docs/index.html`, format `last.date` and
`lastTeamGame.date` with `fmtDate(iso, { month: "short", day: "numeric" })`.
`lastTeamGame` is always defined there, because `main()` returns early when
nothing is completed.

**Files.** `docs/index.html`.

**Verify.**
- `make preview`, and check the footer reads e.g. "Last game: Dec 8 vs ...".
  In the temp copy whose path it prints, set the last completed game to
  `played: false`, reload, and check the "Missed ..." sentence is formatted
  too. `docs/` itself is never touched.
- `grep -n '\.date}' docs/index.html` matches exactly those two lines today
  and none afterwards.
- `./run_tests.sh` passes. The font-coverage test in `tests/test_page.py`
  still passes: no new characters are added.

---

## Considered and left out

- **Deriving `HALFWAY`/`SEASON_GAMES` from the schedule length.** The 84 is
  pinned by tests, and the README documents what to change if the league
  changes it. Deriving it would touch the page, `core.js`, `prerender.py` and
  the fixture, for a change that happens rarely and is already caught.
- **Changing the scraper's `User-Agent: Mozilla/5.0`.** It works, and
  changing what the NHL API sees risks being blocked with no benefit to the
  site.
- **Escaping values put into the page's markup (`Core.esc`).** decddfd5
  decided against it because `validate_games` already restricts those
  values. Nothing has changed since.
- **Item 2, skipping the box score for known-missed games.** This was the
  first version's design. It saves requests, but a wrong "missed" record
  would never be corrected until the game log caught up. Replaced by the
  fall-back-on-failure design.
- **Item 2, skipping only for games older than a threshold.** It adds a
  tuning knob for a small request saving. The fallback design already
  removes the false alerts, which were the real problem.
- **Item 7, requiring `--season` on a fresh output file (no fallback).** It
  would make the unattended path fail and alert every hour after a fresh
  clone or a corrupt file. Replaced by the `FALLBACK_SEASON` constant with a
  warning.
- **Item 7, a separate config file for the season.** It would be a third
  place for the season to live, next to `games.json` and the constant.

---

## Rejected feedback

- **Item 3: "consider 4–6 scenarios rather than ten".** Taken in part. The
  harness is table-driven around one shared fixture, as suggested, but it
  has 14 rows, not 4–6. The critique itself asked for the mise, pull and
  commit failures, the combined marker/stranded-push case and the alert-post
  failure. Each row is a few lines in the table, not a separate setup, so
  the cost is in the fixture, which is shared. Rows 1 and 4 (the happy
  paths) stay because they're nearly free, and they're the only ones that
  show a clean run posts nothing and that recovery clears the marker.
- **Item 3: retry a failed "updates resumed" post (remove the marker only
  if the post succeeds).** Not taken. The marker means "an outage alert
  went out and the outage hasn't ended". If a failed "resumed" post left it
  in place, the next *real* failure would find the marker and post nothing,
  so a new outage would go unreported. Missing a "resumed" message costs
  far less than a silent outage. The behaviour stays best-effort, and is now
  documented and tested (row 5).
- **Item 7: a dedicated `--rollover` flag.** Not taken. Under the chosen
  defaulting, a season change can only come from an explicit `--season`,
  and it still needs `--force` after reading the reasons. Going backwards is
  refused even with `--force`. A third flag would add little to this.
- **Item 7: put the season comparison in `check_games`.** Not taken. As the
  critique also suggested as an alternative, it goes in a separate
  `check_season` helper called from `main()`, so `check_games` stays about
  games and its signature and tests don't change.
- **Item 5: "can be deferred if time is tight".** Kept in the plan, last in
  the order. It's a two-line change with no dependencies, so deferring it
  saves nothing.
