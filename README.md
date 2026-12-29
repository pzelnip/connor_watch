# Connor Watch

A small static site that tracks Connor McDavid's 2026–27 season and projects his
final point total from his pace so far. Can he become the first player since
Wayne Gretzky to score 200+ points in a season?

Live site: <https://connor.watch/>

The page shows:

- Projected goals, assists and points over the 84-game season
- A "Road to 200" dial around the projected total: an arc for the points
  banked, a fainter one on to the projected finish with a puck at its tip, and
  marks at his career best (153), the goal (200) and Gretzky's record (215).
  It sweeps up on load (not with reduced motion)
- Where that total would rank among the best seasons in NHL history, and the
  per-game pace he needs to reach 200 next to his actual pace
- A "What if?" slider: pick a points-per-game pace for the rest of the season
  and the dial, total and ranking follow, with the goal lamp lighting up at
  200. The rest of the page keeps to the real projection
- For a returning visitor, after new games: the projection counts up (or
  down) from what they saw last time, with a line saying what changed since
  their last visit
- A sticky copy of the projection that stays in view once the hero scrolls away
- Current and best point streaks. A current streak of 5 games or more glows,
  with a shimmering number and an "On fire" badge
- The Oilers' next game as a matchup card: both crests, each lit in its
  team's colour, and a live countdown to puck drop, with arrows to step
  through the rest of the schedule and a button to jump back to the next game
- His actual point total at the halfway mark (game 42), once it's reached
- A chart of the projection after each game, with a per-game result strip beneath it
  and a fainter line for the same projection through his 153-point 2022–23
  season. Its tooltips run ahead of the current game to the end of the
  schedule, showing the upcoming games and where 2022–23 stood at each one.
  It draws itself in the first time it scrolls into view, and a slow pulse
  on the end dot marks the latest game (neither with reduced motion).
- Where the projection ranks among the best single seasons in NHL history,
  with a bar beside each season's points (hidden on phones). The projected
  row's bar shows his banked points and the projected rest. The first time
  the table scrolls into view, that row climbs up to four places to its rank,
  then its bar grows (not with reduced motion). Hovering a player's name, or
  tabbing to it, shows a short bio with his photo, teams, career totals and
  awards, and a link to his Hockey Hall of Fame page if he's a member. The
  bios are stored in the page, so nothing is fetched from the NHL. Each season
  links to its Wikipedia article
- A game-by-game log under a skyline of the season: a column per game and a
  block per point, goals in orange and assists in ice blue. Drag across it to
  flip through his games. The blocks drop into place the first time it
  scrolls into view (not with reduced motion)

A tab left open keeps up with the hourly data updates: while it's visible, it
checks `games.json` at most every 10 minutes (and when you come back to it),
and reloads if the data changed. A hidden tab never reloads.

To show what changed since your last visit, the page keeps one small
`localStorage` entry, `connorwatch:lastSeen`: the number of completed games,
his points and the projection it last showed. Nothing else is stored, and
nothing leaves the browser. With storage blocked, every visit is a first visit.

## Running it locally

The page loads `games.json` with `fetch`, so it needs to be served over HTTP
(opening `index.html` directly from disk won't work):

```sh
./dev_server.sh
```

This serves `docs/` at <http://localhost:9297> and opens it in your browser.

## Tests

`.tool-versions` sets the Node and Python versions, for both local runs (via
[asdf](https://asdf-vm.com/)) and CI. Set them up once from the repository
root:

```sh
asdf plugin add nodejs && asdf plugin add python && asdf install
```

Then run the tests from anywhere:

```sh
./run_tests.sh
```

The Python tests (`tests/test_*.py`) cover `scrape.py`, `prerender.py`,
`commit_message.py`, `scripts/minify.py`, which commits `scripts/timelapse.py`
picks, and the page's structure, and use only the standard library. They also check that
every logo the page can ask for exists in `docs/logos/` (one per team in
`TEAMS` in `core.js`, and one per row of the history table), as do the icons
it links to. The JavaScript tests
(`tests/js/*.test.js`) cover the pure functions in `docs/core.js` with Node's
built-in test runner, so there's nothing to `npm install`. If Node isn't set
up, `run_tests.sh` runs the Python tests and says it skipped the rest.

The Python tests also cover `update.sh` (`tests/test_update_sh.py`): it's run
in throwaway git repos with fake `mise`, `uv` and `curl`, through its failure
alerts, the stranded-commit push and the lock. They use `/bin/sh`; set
`UPDATE_SH_SHELL=dash` to run them the way CI's `/bin/sh` does.

CI runs the JavaScript tests once in each time zone listed in
`tests/js/timezones.txt`, since game days depend on the viewer's zone. To do
the same locally, run `ALL_TZ=1 ./run_tests.sh`. CI runs
`ALL_TZ=1 REQUIRE_NODE=1 ./run_tests.sh`: `REQUIRE_NODE=1` makes a missing Node
fail the run instead of skipping the JavaScript tests.

`tests/js/season.test.js` covers the season logic the page draws from, which
also lives in `core.js`: turning `games.json` into full game objects, point
streaks, the history table's ranking, and the halfway-mark numbers.
`tests/js/page.test.js` checks that the page's script parses, that the
`core.js` names and element ids it uses exist, and that the hero dial's drawn
marks match the milestones in `core.js`.

The code that draws the page is covered by a separate browser smoke test,
`tests/smoke/smoke_page.py`, which `run_tests.sh` doesn't run. It loads the
built, minified page in Chromium with a made-up season and tries the slider, the next-game
arrows, the skyline and the history table's toggle:

```sh
make smoke
```

It needs Node, and uv, which fetches Playwright; Playwright then downloads Chromium the
first time. CI runs it in its own workflow
([`.github/workflows/smoke.yml`](.github/workflows/smoke.yml)), when the page
or the test changes but not for data updates. On `main`, a failure blocks the
deploy. It doesn't check how the page looks or how the animations play, so
check those by hand with `./dev_server.sh`.

### Python version

The Python version is pinned in two places: `.tool-versions` (installed by asdf
for local runs, by CI, and by [mise](https://mise.jdx.dev/) for the cron update)
and `pyproject.toml`'s `requires-python` (what `uv run` checks the interpreter
against). Change both together; `tests/test_versions.py` fails if they differ.
uv is set never to download a Python of its own, so after a change run
`mise install python` on the cron machine before its next run pulls the change,
or that run fails.

## Make targets

The `Makefile` wraps the scripts above:

```sh
make test   # run the Python and JavaScript tests
make smoke  # test the page in a real browser (needs uv, which fetches Playwright)
make lint   # lint the shell scripts (shellcheck) and Python (ruff); CI runs this too
            # (needs shellcheck, and uv or pipx to fetch the pinned ruff)
make run    # serve the site locally and open it in a browser
make preview  # serve a deploy-like build (SHA stamped, prerendered, minified) on port 9298
make build DIR=path  # apply the deploy transforms to a copy of docs/ in place
make timelapse  # render .timelapse/connorwatch-timelapse.mp4: the site through its history
make clean  # remove __pycache__, *.pyc and .DS_Store files
```

`make run` serves `docs/` as it is in the repo, so the footer shows
`__GIT_SHA__` and the hero waits for the script. `make preview` copies `docs/`
to a temporary directory, applies the same transforms as the deploy
(`scripts/build.sh`) and serves the copy, so you can check deploy-time changes
before they reach `main`. To audit a page, run
`scripts/lighthouse.sh URL NAME [desktop]`: it installs a pinned Lighthouse in
a temporary directory and writes `lighthouse-reports/NAME.json` and `.html`.

`make timelapse` (`scripts/timelapse.py`) makes a video that scrolls through
the site as it was at each commit that changed it, with that commit's own
`games.json` and its clock set to the commit's date. Commits that only change
`games.json`, or touch nothing the site serves, are skipped, and of the rest
it shows every third (`--every N` to change that), captioned with a version
number and the commit date, crossfading between them.
It needs uv, which fetches Playwright, Chromium and ffmpeg into its cache.
Screenshots are cached in `.timelapse/shots/`, so a rerun only captures new
commits (pass `--recapture` to the script to redo them all).

Run `make` with no target to list them.

## Deployment

Every push to `main` runs the tests, then deploys `docs/` to GitHub Pages only
if they pass and `docs/`, `prerender.py`, `scripts/build.sh` or
`scripts/minify.py` changed
(everything that shapes the live page), via
[`.github/workflows/deploy.yml`](.github/workflows/deploy.yml). A push that
touches only other files (tests, other scripts, the README) runs the tests but
doesn't deploy; run the workflow by hand (Actions → Deploy to GitHub Pages → Run
workflow) to deploy anyway.
Pushes to other branches run the tests too, and pull requests show that result
([`.github/workflows/tests.yml`](.github/workflows/tests.yml)). A failing test
on `main` blocks every deploy, including data updates, until it's fixed.
When the page itself changed, not just `games.json`, the deploy waits for the
smoke test too. "Changed" means since the last successful run on `main`, so a
page that fails the smoke test stays off the live site, and holds back later
data updates, until the test passes.

The deploy runs [`scripts/build.sh docs`](scripts/build.sh), which replaces
the `__GIT_SHA__` placeholder in the page footer with a link to the deployed
commit, and the `__BUILD__` placeholder in the `core.js` URL with the commit's short SHA, so browsers don't pair a new page with a
cached `core.js`. It then runs `prerender.py`. That writes the current projection
from `games.json` into the page's hero and its description and Open Graph tags,
so the number shows before the script runs and link previews (Slack, iMessage,
social) say what he's on pace for. The page's script still recomputes it on
load. Last, [`scripts/minify.py`](scripts/minify.py) minifies the CSS and
JavaScript with a pinned esbuild, run through `npx`. The files in `docs/` stay
readable; only the deployed copy is minified. If that step fails (npm is down,
say), the deploy goes ahead unminified, with a warning on the run's page.

If the `SLACK_WEBHOOK_URL` repository secret is set, each run posts one
notification to that Slack channel: success, skipped (tests passed but none of
the site's files changed), or failure if the tests, the smoke test or the deploy failed.
It quotes the headline of the latest commit in the push, skipping merge commits
unless there's nothing else; a manual run has none.

## Updating the data

After each game, refresh `docs/games.json` from the public NHL API, then commit
and push it to redeploy:

```sh
python3 scrape.py
```

It only uses the Python standard library. It downloads the Oilers' schedule and
McDavid's game log, then writes one entry per regular-season game. Upcoming games
are placeholders until they're played.

### The guard against bad data

Before writing, `scrape.py` checks the new games' fields and compares them,
and their season, with the file it would replace. If anything looks wrong it prints every reason, leaves `games.json`
(and so the live site) as it was, and exits with status 1. The file is also
written atomically, so a crash never leaves it half-written.

Refused even with `--force`:

- fewer than 40 games (no real season is that short), including none
- a game with no `id`, or two games with the same `id`
- a game field that isn't shaped as expected (e.g. an opponent that isn't
  three capital letters, a negative score, stats on a game he didn't play).
  The first five such fields are listed, followed by a count of the rest.
- a season earlier than the one in the file

Refused unless `--force`:

- the old file is missing, doesn't parse, isn't a `{"games": [...]}` object,
  or has fewer than 80 games; and, if so, fewer than 80 new games
- a different (later) season than the one in the file
- fewer games, fewer played games or fewer total points than before
- a game that was completed before is missing or no longer completed
- every game he played is tentative (none from the game log yet)
- more than 3 tentative games, or more than 1 new tentative game
- more than 1 new missed game
- the old file has no game `id`s, so games can't be matched

Requests to the NHL API are retried three times (after 5 s, 30 s and 2 min)
on network failures and timeouts (including a connection dropped
mid-response), server errors and rate limiting. Each retry is noted in the
output, so a blip that was ridden out still shows in the log. A final game missing from his game log whose box
score still can't be fetched or decoded is left as upcoming, and the output
says so; a later run fills it in. If the file already recorded it as a game he
missed, it's kept as missed. A box score that loads but isn't shaped as
expected fails the run loudly, rather than being read as "didn't dress".

After checking the reasons by hand, write the data anyway with:

```sh
./update.sh --force   # or: python3 scrape.py --force
```

then look over the commit it pushes with `git show`. Stat corrections that take
a point away are an example of a real change that needs this.

**Season rollover:** once the new schedule is published, run
`./update.sh --season 20272028` once and read the reasons it's refused for
("season changed", and last season's completed games being gone). Once they're
what you expect, run it again with `--force`. After that, runs read the season
from `games.json`: `scrape.py` writes it there, and the page and `prerender.py`
label the season (the header tag, the projected row in the history table, and
the link-preview description) from it. If the rollover run doesn't write (a
reason that's refused even with `--force`, such as too few games before the
schedule is published), later runs keep using the old season. If the league
changes the season's length from 84 games, `tests/test_prerender.py` fails.
Update `SEASON_GAMES` in `index.html`, `HALFWAY` in `prerender.py`, and the 84s
hard-coded in `tests/test_prerender.py` and `tests/test_page.py`.
Also update McDavid's career totals, `through` season and awards by hand in
`PLAYERS` in `index.html`, for his bio in the history table.

**Missing or corrupt `games.json`:** with no season to read, the scraper falls
back to `FALLBACK_SEASON` in `scrape.py`, and warns that it has. The guard still
refuses to write (the old file is unusable) until someone runs it with
`--force`. `FALLBACK_SEASON` is only used in this case, so it only needs
updating now and then.

### Running it from cron

`update.sh` pulls, runs the scraper, and commits and pushes `games.json` only if
it changed. Any arguments are passed to `scrape.py`. It's meant for cron on a
machine with push access to the repo.

`commit_message.py` writes the commit message by comparing the new `games.json`
with the committed one:

```text
Game 41 (WSH): Connor 1G 1A, Oilers lost 4-2

Oilers lost 4-2. Connor had 1 goal, 1 assist for 2 points in 23:30 of ice time.
```

The headline ends in "(provisional)" while the stats are from the box score; the
commit that replaces them says "stats now official". Schedule changes and later
corrections say so instead of giving the result. If the script fails, the data is
still committed, as "Update game data" and the time.

The cron machine needs both [uv](https://docs.astral.sh/uv/) and
[mise](https://mise.jdx.dev/). mise installs Python; uv runs it. `update.sh`
asks mise for the Python in `.tool-versions` (see
[Python version](#python-version)) and has `uv run` use it. uv never downloads
a Python of its own, so install it first, from the clone:

```sh
mise install python
```

mise installs a prebuilt Python by default. To build it from source instead,
run `mise settings set python.compile 1` first.

cron's `PATH` is minimal, so put the folders `which uv` and `which mise` print
on the cron line, as full paths (not `$HOME` or `~`). uv's installer puts it in
`~/.local/bin`; mise installed with apt is in `/usr/bin`:

```cron
17 * * * * PATH=/home/you/.local/bin:/usr/bin:/bin /path/to/connor_watch/update.sh >> /path/to/update.log 2>&1
```

To check the setup, run the script from the clone with only that `PATH`, as
cron would. This is a real run, so it pushes any new data:

```sh
env -i HOME="$HOME" PATH=/home/you/.local/bin:/usr/bin:/bin ./update.sh
```

If mise keeps its data somewhere other than `~/.local/share/mise`, set
`MISE_DATA_DIR` on the cron line too.

Each run logs the uv, mise and Python versions it used, and the Python's path.
`uv run` creates a `.venv/` folder, which git ignores, and leaves the committed
`uv.lock` as it is, so the clone stays clean.

If any step fails (finding mise's Python, `git pull`, the scraper refusing or
failing, `git commit` or `git push`), `update.sh` exits with status 1 and the
output goes to the log (and cron's mail, if `MAILTO` is set). If the
`SLACK_WEBHOOK_URL` environment variable is set, it also posts an alert to
Slack naming the step that failed, with the last lines of its output: once per
outage. It remembers an alert was sent with an `.update-failing` file, which
git ignores; if the failure alert's post fails, the next run tries again. Once
a run's pull, scrape and every push have succeeded, it posts "updates resumed"
and removes the file. That post is best-effort: the file is removed even if it
fails, so the next real failure still alerts. The alert is built without Python, so it still goes out when mise
or uv is what's broken (it does need `curl`). Set the URL on the cron line or
in a file outside the repo, never in the repo itself:

```cron
17 * * * * PATH=/home/you/.local/bin:/usr/bin:/bin SLACK_WEBHOOK_URL=https://hooks.slack.com/... /path/to/connor_watch/update.sh >> /path/to/update.log 2>&1
```

If a commit was made but its push failed, the next run pushes it ("Pushed N
earlier unpushed commit(s)"), even if there's no new data.

Only one run works at a time. A run takes a lock, the `.update.lock/` folder
(which git ignores), and removes it when it exits:

- If another run is still going, the new one logs "another run is in progress"
  and exits 0 without alerting.
- If the run holding the lock is no longer running (it was killed, or the
  machine rebooted), the lock is stale: the new run logs "reclaimed stale
  lock" and carries on.
- If the run holding the lock is still running after 2 hours, it has probably
  hung. The new run alerts ("update failed at lock") and exits 1, without
  touching the lock. Check the process named in the alert (its PID is in
  `.update.lock/pid`), kill it if it's stuck, and remove `.update.lock/` if
  it's still there. The next run then carries on as normal.

## Files

| File                           | What it is                                                     |
| ------------------------------ | -------------------------------------------------------------- |
| `docs/index.html`              | The site: markup, styles and the page's JavaScript             |
| `docs/core.js`                 | Pure functions shared by the page and the tests                |
| `docs/games.json`              | Per-game data written by `scrape.py`                           |
| `docs/logos/`                  | Team logos (light and dark variants), and the Hall of Fame's   |
| `docs/players/`                | Player headshots for the history table's bios, from the NHL    |
| `docs/fonts/`                  | Self-hosted fonts (trimmed), their licenses and `SOURCES.md`   |
| `scrape.py`                    | Fetches the data from the NHL API                              |
| `update.sh`                    | Scrapes, then commits and pushes any changes                   |
| `commit_message.py`            | Describes a data update, for `update.sh`'s commit message      |
| `prerender.py`                 | Bakes the projection into the page at deploy                   |
| `dev_server.sh`                | Serves the site locally                                        |
| `scripts/build.sh`             | The deploy transforms: stamps the SHA, prerenders, minifies    |
| `scripts/minify.py`            | Minifies the built page and `core.js`, with esbuild            |
| `scripts/preview.sh`           | Serves a deploy-like build of `docs/` (`make preview`)         |
| `scripts/lighthouse.sh`        | Runs a pinned Lighthouse against a URL and saves the reports   |
| `scripts/fetch_fonts.sh`       | Re-downloads and trims the fonts; `--refresh` gets new ones    |
| `scripts/timelapse.py`         | Renders a video of the site through its history                |
| `run_tests.sh`                 | Runs the Python and JavaScript tests                           |
| `Makefile`                     | Targets: `test`, `smoke`, `lint`, `run`, `preview`, `build`, `timelapse`, `clean` |
| `performance/`                 | Load-time measurements of the live site, and how to repeat them |
| `tests/`                       | Python tests, and JavaScript tests in `tests/js/`              |
| `tests/smoke/`                 | Browser smoke test (`make smoke`)                              |
| `tests/fixtures/`              | Test cases shared by the Python and JavaScript tests           |
| `tests/test_versions.py`       | Checks the two Python version pins match                       |
| `.tool-versions`               | Node and Python versions, for asdf, mise and CI                |
| `pyproject.toml`               | uv settings and Python pin, for the cron update                |
| `uv.lock`                      | uv's lock file (only records the Python pin)                   |
| `.gitignore`                   | Ignores local-only files (listed below the table)              |
| `.vscode/`                     | VS Code tasks, and a `settings.json.template` to copy          |
| `.github/workflows/tests.yml`  | Runs the tests on branch pushes (and for deploys)              |
| `.github/workflows/smoke.yml`  | Runs the browser smoke test when the page changes              |
| `.github/workflows/deploy.yml` | Tests, then deploys `docs/` to GitHub Pages                    |
| `CLAUDE.md`                    | Instructions for Claude Code in this repo                      |
| `auto-improve.toml`            | Settings for automated improvement runs                        |
| `.auto-improve/`               | Plans, critiques and notes from automated improvement runs     |

`.gitignore` ignores `update.sh`'s alert marker (`.update-failing`) and lock
(`.update.lock/`), `__pycache__/`, `.venv/`, `lighthouse-reports/`, `.timelapse/`
and your own `.vscode/settings.json`.

### `games.json` keys

To keep the file small it stores only raw facts; the page works out game
numbers, full team names and running totals itself. Keys that don't apply are
left out.

| Key                      | Meaning                                                       |
| ------------------------ | ------------------------------------------------------------- |
| `id`                     | NHL game id                                                   |
| `date`                   | Game date (`YYYY-MM-DD`)                                      |
| `start`                  | Puck drop in UTC (ISO 8601)                                   |
| `oppon`                  | Opponent's 3-letter abbreviation                              |
| `home`                   | `true` for a home game                                        |
| `played`                 | `true` if McDavid played (false for upcoming or missed games) |
| `edm_score`, `opp_score` | Final score (only once the game is over)                      |
| `ot`                     | `"OT"` or `"SO"` if the game went past regulation             |
| `g`, `a`                 | Goals and assists                                             |
| `sog`                    | Shots on goal                                                 |
| `+/-`                    | Plus-minus                                                    |
| `toi`                    | Time on ice (`mm:ss`)                                         |
| `ppp`                    | Power-play points                                             |
| `tentative`              | `true` if stats are from the box score (log not updated yet)  |

## License

The code and data in this repo are released under [CC0](LICENSE).

The fonts in `docs/fonts/` (Bebas Neue, Barlow and Barlow Condensed) are not
covered by that license: they're under the SIL Open Font License, Version 1.1.
See the `*-OFL.txt` files there, and `SOURCES.md` for where each file came from.

The team logos in `docs/logos/` are trademarks of the NHL and its teams and are not
covered by that license. This is an unofficial fan site and is not affiliated
with the NHL or the Edmonton Oilers.

