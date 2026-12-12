# Implementation notes (55c80edc)

All seven items were implemented, in the planned order 1 → 2 → 7 → 3 → 6 → 4 → 5.
None were dropped. Final state: `ALL_TZ=1 REQUIRE_NODE=1 ./run_tests.sh` passes
(113 Python tests; the 47 JavaScript tests in every listed time zone), and
`make lint` passes.

Commits:

1. `5804e47` Retry and classify mid-response network failures in fetch_json
2. `65ef492` Keep a game already recorded as missed when its box score can't be fetched
3. `f296466` Take the scraper's default season from games.json, not a literal (item 7)
4. `fbef1d5` Send "updates resumed" only once every step has succeeded (item 3a)
5. `8536ec6` Add automated tests for update.sh (item 3b)
6. `c040886` Have CI run the tests through run_tests.sh (item 6)
7. `cdcc0ce` Bring the README's guard section up to date (item 4)
8. `aec6b2d` Format the footer's dates like the rest of the page (item 5)

## Decisions and deviations

- **Item 1.** `import socket` was dropped from `scrape.py`: `socket.timeout`
  is an alias of `TimeoutError` (an `OSError`), so the new `OSError` rule
  covers it. The `IncompleteRead` box-score case was added to the existing
  `FetchBoxscoreStatsTest` failure loop rather than as a separate method.
- **Item 2.** Kept games are reported through `pending` with the reason
  `"box score unavailable, kept as missed"` (the plan's preferred option).
  The new `MainTest` case was run against the previous `scrape.py` and was
  refused with "completed game missing", as the plan predicted.
- **Item 7.** `FakeApi` itself records the URLs it's asked for (a `urls`
  list) instead of a separate wrapper. `setUp` passes `--season 20262027`
  explicitly. The "later season" test checks both the refusal and the
  written `season` after `--force`.
- **Item 3.** Split into two commits as planned: 3a (`update.sh` + README)
  first, then the harness. Row 11 was confirmed to fail against the old
  `update.sh` ordering and pass with the new one.
  - **dash:** dash is installed locally (`/bin/dash`), and the harness passes
    with `UPDATE_SH_SHELL=dash` as well as with macOS `/bin/sh`.
  - **Mutation checks** (by hand, not committed):
    - Removing `touch "$MARKER"` from `fail()` fails rows 2, 6–10 and 14.
      It does *not* fail row 11, which the plan expected: row 11 creates the
      marker in its setup, so it doesn't depend on `fail()` creating it.
      The mutation is still caught by row 2 and others.
    - Making `on_exit` skip `fail` fails rows 2, 3, 6–11 and 14.
    - Dropping `json_string`'s quote escaping makes row 2's post fail to
      parse (an error in that subtest).
  - **Run time:** about 6 s for the file, so no restructuring was needed.
  - The harness isolates git from the user's config (`HOME`,
    `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`), so a global
    commit-signing or hooks setting can't affect it. The template also
    includes the repo's `.gitignore`, so the marker and lock stay ignored as
    in a real clone.
  - The fake curl logs every post *attempt*, including ones it then fails
    (`FAKE_CURL_STATUS=22`), so every attempted post is also checked to be
    valid JSON.
- **Item 6.** The workflow change can only be checked by a push, and nothing
  was pushed in this run. So the first real CI run of `run_tests.sh`, and of
  `tests/test_update_sh.py` under Ubuntu's dash `/bin/sh`, will be the next
  push. The local checks from the plan passed: `NODE=/nonexistent` exits 0
  with the skip message, and with `REQUIRE_NODE=1` too it exits 1 after the
  Python tests.
- **Item 4.** Beyond the planned additions, the "old file unusable" entry
  now also names the not-a-`{"games": [...]}`-object case and the "fewer than
  80 new games" follow-on reason, which `check_games` can produce but the
  README didn't mention. The guard's opening sentence now mentions the field
  and season checks too.
- **Item 5.** Instead of a manual `make preview`, the footer was checked in
  headless Chrome against a built temp copy of `docs/` (served on a spare
  port), both as-is and with the last completed game edited to a missed one.
  It showed "Last game: Dec 8 @ Minnesota Wild ..." and "Missed the Oilers'
  most recent game (Dec 8 @ Minnesota Wild)". `docs/` itself wasn't touched.
  `grep -n '\.date}' docs/index.html` now matches nothing.
