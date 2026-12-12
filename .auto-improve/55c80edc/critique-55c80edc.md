# Critique of improvements-55c80edc.md (revised)

## Overall

The revision is a substantial improvement. It addresses every major issue from
the first critique:

- The order is now `1 → 2 → 7 → 3 → 6 → 4 → 5`, and the plan explains why
  item 7 must follow item 2 and why item 3 must precede item 6.
- Item 2 keeps the box score as the correction path and falls back to the old
  record only when the fetch fails; it adds the `LOG_LAG` bypass and the
  `MIN_GAMES` check that the first version lacked.
- Item 7 has a `FALLBACK_SEASON` for the unattended path, a separate
  `check_season` instead of changing `check_games`, and validation for an
  explicit `--season`.
- Item 1 narrows retries to the transient `http.client` errors and extends the
  `FetchJsonTest` helper, rather than retrying every `HTTPException`.
- Item 4 corrects the "five reasons" wording and the malformed-box-score
  overpromise.
- Item 3 makes the two alert decisions in 3a and covers `mise`, `pull`,
  `commit`, the combined marker/stranded-push case, and the failed "resumed"
  post.
- Item 6 uses `NODE`/`REQUIRE_NODE` instead of trimming `PATH`, and fixes the
  `DeployTest` misreference.

I checked the line references against the current tree and they are accurate.
The baseline is also accurate: 91 Python tests, 47 JavaScript tests (46 pass,
1 skipped locally).

The remaining issues are small and mostly in the Verify sections, not in the
design. They don't require another plan revision, but an implementer should
handle them.

## Remaining notes

### 1. Item 7: `--season 2027` is a `SystemExit`, not a return code

The plan says "`--season 2027`: exit 2, nothing fetched". An argparse error
(`ap.error`) calls `sys.exit(2)`, so `scrape.main()` raises `SystemExit(2)`
rather than returning 2. The existing `MainTest.run_main` helper does
`code = scrape.main([...])` and returns `code`; it would propagate the
exception and never set `self.out`/`self.err`. The test needs a separate
helper or `with self.assertRaises(SystemExit) as cm:` and
`self.assertEqual(cm.exception.code, 2)`. State that in the Verify bullet, or
an implementer following it literally will write a failing test.

### 2. Item 3, row 13: the stale-lock scenario needs a successful scrape

Row 13 says "`.update.lock/pid` holds a dead PID | exit 0. 'reclaimed stale
lock'. The lock is gone afterwards." After `update.sh` reclaims the lock it
continues with `mise`, `pull` and the scrape. With `FAKE_SCRAPE` unset, the
fake `uv` falls through to its "anything else: exit 99" branch, so the run
exits 1 and posts a failure alert. Add `FAKE_SCRAPE=same` (or `change`) to row
13's setup. This is the clearest concrete error in the table.

### 3. Item 3: the row 11 mutation check is not reliable

The plan says "delete `touch \"$MARKER\"` in `fail()`, and check rows 2 and 11
fail." Row 11's setup already has `.update-failing` present, so `fail()` sees
the marker and doesn't post whether or not it touches it. Deleting the
`touch` only makes row 11 fail if the marker is created by a *previous run* in
the same test (e.g. a row-9-like failing push), not if the fixture creates it
directly. Either say row 11 is built by a failing run (so the mutation is
meaningful), or drop row 11 from that mutation check and keep row 2.

### 4. Item 2: `build()` needs a `known_missed` parameter

`BuildGamesTest`'s helper (`tests/test_scrape.py:79-83`) calls
`scrape.build_games(..., now=now, boxscore=boxscore)`. The new tests need to
pass `known_missed`, so the helper must accept and forward it. The plan says
"using the existing `build()`/`FakeBoxscore` helpers" without mentioning that
change. Also say that `known_missed` is added *last* to `build_games`'s
signature (`scrape.py:126`) so the existing keyword calls and positional
`build_games(schedule, log)` call in `main()` stay valid.

### 5. Item 7: define what "old file has no usable season" means

`read_season` deliberately returns a season for a file whose `games` field is
malformed. `read_old` returns a problem for that same file. The plan's
`check_season` says "`old` is None (the old file has no usable season): no
reasons", but it doesn't say whether `main()` passes the readable `season`
even when `read_old` says the file is unusable. Decide explicitly:

- If the season field is readable, compare it (the season is still known); or
- if the whole file must be usable, pass `None` when `read_old` fails.

Both are defensible, but they differ for a corrupt file whose `season` is
later than the requested one. A sentence and a `CheckSeasonTest` case pin it
down.

### 6. Item 7: the "unpublished season" claim assumes an empty schedule

The plan says a mistyped later season "returns too few games, which is refused
even with `--force`". `fetch_json` does not catch a 404; if the API returns
`HTTPError(404)` for an unpublished season, the run fails with a traceback
before `check_games` ever sees "too few games". The test uses `FakeApi([], [])`,
which only covers the empty-schedule case. Qualify the README/plan wording
("if the API returns an empty schedule") or add a test for the 404 path. The
existing README makes the same assumption, so this is a clarification rather
than a regression.

### 7. Item 7: two reads of the same file

`main()` is specified to call `read_old(out)` and `read_season(out)`. Both read
and parse the file. With `update.sh`'s lock this is unlikely to matter, but a
manual `scrape.py` alongside a cron run could see two different versions
between the reads. Either parse once and derive both results, or note that the
two reads are intentional and the race is accepted. Also add a permissions
case to `ReadSeasonTest`: `read_old` folds a `PermissionError` into "it
doesn't parse (...)", and `read_season` should say what it actually is.

### 8. Item 3: how row 11 reaches its setup

Row 11 needs `.update-failing`, an unpushed commit and a failing pre-receive
hook. The table says that state but not how to build it. The simplest route is
to run `update.sh` once with `FAKE_SCRAPE=change` and the hook failing (row 9's
setup), which creates the marker and the stranded commit. Say so, or build the
commit by hand and `touch .update-failing`; the mutation note in section 3
depends on which you choose.

### 9. Item 3: row 5's post log

The fake `curl` appends `--data` to `$FAKE_CURL_LOG` before it exits 22, so
row 5's attempted "resumed" post appears in the log even though the post
failed. The row says "the marker is gone (best-effort)" but not whether the
test should see zero posts or one attempted post. Assert the marker and exit
code, and either ignore the log or expect the attempted post explicitly.

### 10. Item 6: `TestsWorkflowTest` is a slightly odd fit for `test_page.py`

`tests/test_page.py`'s docstring says it checks "the page's structure", while
`DeployTest` already reads `deploy.yml` and `build.sh`. A workflow test is
therefore defensible next to `DeployTest`, but a new `tests/test_workflows.py`
would be cleaner and would keep the page tests about the page. Either is fine;
just don't let the test read `tests.yml` through a helper that assumes the
deploy file.

### 11. Item 1: add the `http.client` import

The plan uses `http.client.IncompleteRead`, `BadStatusLine` and `InvalidURL`,
but `scrape.py` imports only `urllib.error`/`urllib.request` today. The change
list should mention `import http.client` (and the tests need it too).

### 12. Item 7: the fallback constant can go stale

If `FALLBACK_SEASON` is not updated, a fresh clone or a deleted `games.json`
fetches the old season. The guard still refuses to write (old file unusable)
unless someone uses `--force`, so this is not a silent data corruption, but a
`--force` run on a fresh clone can write the wrong season. The README note
should say that, not only "update the constant from time to time".

### 13. Item 4: the README's season wording has a missing-file edge case

"a season earlier than the one in the file" is true only when the file has a
readable season. With a missing or season-less file, `check_season` gets
`old = None` and does not refuse. Since the sentence is under "Refused even
with `--force`", a reader could infer that a fresh clone refuses a backwards
season; it doesn't. "a season earlier than the one in the file (when the file
has a readable season)" is more accurate.

### 14. Item 3: 14 rows is a lot, but the shared fixture keeps it defensible

The plan answers the earlier "4–6 scenarios" concern by making the harness
table-driven around one fixture, and it now covers the failure paths that
matter. The remaining cost is maintenance: every change to `update.sh`'s
output or ordering can touch several rows. That is acceptable for the
unattended path, but keep the runtime note (measure it, move shared work into
`setUpClass` if it exceeds ~20 s) and prefer asserting on the parsed POST
payloads over exact log text.

## What is now right

- **Ordering.** `1 → 2 → 7 → 3 → 6 → 4 → 5` is correct: item 7 owns the final
  `main()` order, item 3 must land before item 6's CI change, and item 4
  describes the final behavior.
- **Item 2.** Keeping the box score and falling back only on failure is the
  right tradeoff; it removes the hourly false alarms without freezing a wrong
  "missed" record. The `MIN_GAMES` and `LOG_LAG` details are now explicit.
- **Item 7.** `FALLBACK_SEASON`, `valid_season`, `read_season`, and a separate
  `check_season` are the right shape. Refusing a backwards season even with
  `--force` and allowing a later one only with `--force` matches the existing
  guard philosophy.
- **Item 1.** `TRANSIENT_HTTP = (IncompleteRead, BadStatusLine)` avoids the
  `InvalidURL` trap, and the `ReadFails` helper expresses the new failures at
  the right layer.
- **Item 4.** "First five fields, then a count" and "fetched or decoded" are
  accurate against `validate_games` and `fetch_boxscore_stats`, and the
  malformed-box-score note is a good addition.
- **Item 5.** The two footer uses are the only raw `${...date}` values, and
  `fmtDate` is the right formatter.
- **Item 6.** `NODE`/`REQUIRE_NODE` is portable and testable, and replacing
  the duplicated CI steps is a real simplification.
- **Item 3.** 3a's decisions are sound, especially the "resumed" ordering and
  the best-effort documentation of a failed resume post.

## Verdict

VERDICT: NO_MAJOR_ISSUES
