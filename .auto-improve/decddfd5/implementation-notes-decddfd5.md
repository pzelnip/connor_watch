# Implementation notes (decddfd5)

Every item in the plan was implemented, each in its own commit. None were
dropped. `./run_tests.sh` passes (91 Python tests; 46 JavaScript tests, 0
failed), and so do `ALL_TZ=1 ./run_tests.sh` and `make lint`.

## Where the implementation differs from the plan, and why

- **Item 1, pending entries.** The plan asks for `(game, reason)` pairs. The
  "box score unavailable" message has to print the error, and putting the
  error on the game dict would have written it into games.json. So `pending`
  holds `(game, reason, error)` triples, with `error` None for "log lag".
- **Item 1, existing test.** `MainTest.test_empty_game_log` ("box scores
  failing") used to expect "too many new missed games". Failing box scores
  now leave games as upcoming, so the refusal reason is now "completed game
  missing", as the plan's tradeoff section describes. The test was updated.
- **Item 8, upcoming games with stats.** The plan says upcoming games have
  "no score or stat keys". But `build_games` writes a game that's in his log
  and not final in the schedule (live) with stats and no scores, and an
  existing test pins that down. `validate_games` therefore allows stats on a
  non-final game only when `played` is true, and still refuses them on an
  upcoming game he hasn't played (the plan's `g` example).
- **Item 8, optional `Core.esc()`.** Not done. It's optional in the plan, and
  every value it would escape is already restricted by `validate_games` to
  characters that can't break the markup.
- **Item 4, best-only tie.** The plan says best-only "drops McDavid's 2022–23
  season once the projection beats 153, and keeps it otherwise". The existing
  behaviour (which must not change) also drops it at exactly 153, because the
  projected row sorts ahead of an equal total. The test pins that down.
- **Item 4, `halfwayStats` shape.** `second.rate` and `second.trend` are
  null until he plays a second-half game. The page reads the halfway game
  itself (`completed[HALFWAY - 1]`) for its date and opponent.
- **Item 6, before the first game.** `prerender.py` also fills the season
  tag (and the season in the default meta descriptions) when nobody has
  played yet. Otherwise the page would show last season's label in the gap
  between rollover and the first game. The descriptions it writes once games
  are played say "in 2026–27" in place of "this season".
- **Item 5, ruff 0.17.7.** Its default rule set is broader than older
  versions' and flagged imports, `datetime.UTC`, `re` flag aliases, nested
  `with`s, a blind `except` in a test helper, and missing exec bits. All are
  fixed in the lint commit. The one `noqa` (SIM115 in `write_games`) has a
  reason.
- **Follow-up commit.** The 9c retry tests leaked `HTTPError`s
  (ResourceWarnings in the test output). This was fixed in a separate commit
  at the end.

## Checks that couldn't be fully run here

- **Item 2.** The manual matrix was run against a scratch clone and bare
  repo, with fake `mise`/`uv` controlling the scrape step and a local HTTP
  listener in place of `nc` (macOS `nc` doesn't answer HTTP, so curl would
  time out and the marker logic couldn't be checked). The results are in the
  commit message. It was run under macOS's `/bin/sh` (bash in POSIX mode)
  only, not dash.
- **Items 5 and 9d in CI.** Nothing was pushed (the pipeline didn't ask for a
  push), so the Tests workflow's new lint step and the timezones-file loop
  haven't run on GitHub yet. Both were run locally.
- **`make preview` side by side with the live site (items 4, 6, 9a).** Not
  done, since this run has no browser. Instead: the old and new logic were
  compared directly in Node (identical results, see the item 4 commit),
  `fmtDate` output was compared for several dates and option sets, the
  inline script was syntax-checked with `node --check`, and
  `scripts/build.sh` was run on copies of docs/ with and without `season`.
- **9b on macOS with `open`.** Not run, to avoid opening a browser. The
  fallback path (no `open`/`xdg-open`) and the 127.0.0.1-only binding were
  checked.
