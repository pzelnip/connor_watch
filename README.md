# Connor Watch

A small static site that tracks Connor McDavid's 2026–27 season and projects his
final point total from his pace so far. Can he become the first player since
Wayne Gretzky to score 200+ points in a season?

Live site: <https://pzelnip.github.io/connor_watch/>

The page shows:

- Projected goals, assists and points over the 84-game season
- Points banked toward 200, with the projected finish marked on the same bar,
  and the per-game pace he needs to reach 200 next to his actual pace
- A sticky copy of the projection that stays in view once the hero scrolls away
- Current and best point streaks
- The Oilers' next game
- His actual point total at the halfway mark (game 42), once it's reached
- A chart of the projection after each game, with a per-game result strip beneath it
- Where the projection ranks among the best single seasons in NHL history
- A game-by-game log, with a strip of every game coloured by points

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
asdf plugin add nodejs && asdf install
```

Then run the tests from anywhere:

```sh
./run_tests.sh
```

The Python tests (`tests/test_*.py`) cover `scrape.py`, `prerender.py` and the
page's structure, and use only the standard library. The JavaScript tests
(`tests/js/*.test.js`) cover the pure functions in `docs/core.js` with Node's
built-in test runner, so there's nothing to `npm install`. If Node isn't set
up, `run_tests.sh` runs the Python tests and says it skipped the rest.

The code that draws the page itself isn't covered by the tests, so check it by
hand with `./dev_server.sh`.

## Deployment

Every push to `main` runs the tests, then deploys `docs/` to GitHub Pages only
if they pass, via [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml).
Pull requests and pushes to other branches run the tests too
([`.github/workflows/tests.yml`](.github/workflows/tests.yml)). A failing test
on `main` blocks every deploy, including data updates, until it's fixed.

The deploy replaces the `__GIT_SHA__` placeholder in the page footer with a
link to the deployed commit, and the `__BUILD__` placeholder in the `core.js`
URL with the commit's short SHA, so browsers don't pair a new page with a
cached `core.js`. It then runs `prerender.py`. That writes the current projection
from `games.json` into the page's hero and its description and Open Graph tags,
so the number shows before the script runs and link previews (Slack, iMessage,
social) say what he's on pace for. The page's script still recomputes it on
load.

If the `SLACK_WEBHOOK_URL` repository secret is set, each run posts one
notification to that Slack channel: success, or failure if either the tests or
the deploy failed.

## Updating the data

After each game, refresh `docs/games.json` from the public NHL API, then commit
and push it to redeploy:

```sh
python3 scrape.py
```

It only uses the Python standard library. It downloads the Oilers' schedule and
McDavid's game log, then writes one entry per regular-season game. Upcoming games
are placeholders until they're played.

To automate it, `update.sh` pulls, runs the scraper, and commits and pushes
`games.json` only if it changed. It's meant for cron on a machine with push
access to the repo:

```cron
17 * * * * /path/to/connor_watch/update.sh >> /path/to/update.log 2>&1
```

## Files

| File                           | What it is                                         |
| ------------------------------ | -------------------------------------------------- |
| `docs/index.html`              | The site: markup, styles and the page's JavaScript |
| `docs/core.js`                 | Pure functions shared by the page and the tests    |
| `docs/games.json`              | Per-game data written by `scrape.py`               |
| `docs/logos/`                  | Team logos (light and dark variants)               |
| `scrape.py`                    | Fetches the data from the NHL API                  |
| `update.sh`                    | Scrapes, then commits and pushes any changes       |
| `prerender.py`                 | Bakes the projection into the page at deploy       |
| `dev_server.sh`                | Serves the site locally                            |
| `run_tests.sh`                 | Runs the Python and JavaScript tests               |
| `tests/`                       | Python tests, and JavaScript tests in `tests/js/`  |
| `.tool-versions`               | Node and Python versions, for asdf and CI          |
| `.github/workflows/tests.yml`  | Runs the tests on pull requests and branch pushes  |
| `.github/workflows/deploy.yml` | Tests, then deploys `docs/` to GitHub Pages        |

### `games.json` keys

To keep the file small it stores only raw facts; the page works out game
numbers, full team names and running totals itself. Keys that don't apply are
left out.

| Key                      | Meaning                                                       |
| ------------------------ | ------------------------------------------------------------- |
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

The team logos in `docs/logos/` are trademarks of the NHL and its teams and are not
covered by that license. This is an unofficial fan site and is not affiliated
with the NHL or the Edmonton Oilers.

