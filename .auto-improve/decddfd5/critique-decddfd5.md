# Critique of improvements-decddfd5.md (revised)

## Overall

The revision addresses the major issues from the first critique: item 1 now defines unavailable-vs-absent semantics and the pending reason/message; item 2 has a concrete lock/stale-lock policy, a single alert path, stranded-commit handling, and a Python-free alert fallback; item 4/6/7 scopes and interfaces are much clearer; item 5 makes linting concrete; item 7 picks one mechanism; item 8 specifies conditional validation rules; and the ordering/dependency section is realistic. The remaining issues are small implementation clarifications rather than plan-level problems.

## Remaining notes

### 1. Box-score unavailable vs DNP (solid)

- The exception/sentinel choice is resolved (`BoxscoreUnavailable`), and the structural-vs-transport boundary is clear. This fixes the main ambiguity.
- The tradeoff (temporarily lose final score/show as upcoming) is explicitly stated and acceptable.
- Small completeness note: changing `pending` to `(game, reason)` pairs means `main()` and the existing pending-related tests must be updated together (the plan implies this, but implementers should treat it as part of the same API change).
- The `json.JSONDecodeError` catch is appropriately narrow. Keeping missing `playerByGameStats` as a hard failure (`box["playerByGameStats"]`) is the right call.

### 2. `update.sh` failure handling (much improved; a few shell details)

- The stale-lock policy is now safe enough for unattended use: dead-PID lock is reclaimed (logged, not alerted), live recent lock exits 0, live old lock alerts and exits 1 without breaking the lock. This resolves the original stuck-lock hole.
- The single-alert path via `STEP`/`OUT` + `fail`/`EXIT` trap is workable. Implementation should ensure wrapped steps consistently use `if ! OUT=$(cmd 2>&1); then exit 1; fi` (or equivalent) so output is captured and exit status flows to the trap; bare commands under `set -e` would bypass the OUT capture.
- For the EXIT trap, make the "remove lock only if this run took it" and "no alert on clean exit 0" conditions explicit (e.g. a `TOOK_LOCK` flag and checking exit status). Also guard against stale `OUT` by initializing/resetting it per step.
- Store the lock start time as epoch seconds (`date +%s`) rather than a formatted timestamp; comparing ages is then portable across macOS/Linux without `stat` format differences.
- `git rev-list --count @{u}..HEAD` is the right stranded-commit check for this repo's cron setup. If upstream is unexpectedly unavailable/misconfigured, treating that as a normal step failure (captured in `OUT`, alerted as push/step failure) is fine.
- The manual scenario matrix is a reasonable substitute for an automated harness here; include the actual results in the commit message as the plan requests.

### 3. Deploy notify guard (good)

- Guarding before `jq`/`curl` and adding `-m 20` is the right minimal fix. The proposed tests match existing workflow-text test style.

### 4. Pure page logic into `core.js` (good)

- The API boundaries are now clear (`enrichGames` mutates in place, `rankRows` preserves sort/tie semantics, `halfwayStats` takes `halfway` and returns structured data, no locale formatting in core).
- Naming the tests `tests/js/season.test.js` avoids the "page test" misnomer.
- Keep `TEAMS`/`KEYS` internal to `core.js` unless the page needs them; moving them with `enrichGames` is fine either way.

### 5. Lint in CI (concrete)

- Single `make lint` definition, explicit file paths, pinned ruff version, and explicit shellcheck installation are all good choices.
- The SC2064 note for `dev_server.sh` is correctly framed as intentional definition-time expansion.
- Since lint will run over existing code, "fix everything both tools report in the same change" is the right instruction; the implementer should expect a small amount of cleanup outside the feature itself.

### 6. Season source of truth (good)

- Backward-compatible `games.json` `season` field + fallback behavior is sensible, and backfilling `docs/games.json` avoids a dead window.
- One implementation detail: `prerender.py` currently exits if a substitution pattern is not found. Making the season-tag replacement conditional when season is absent/invalid means that specific substitution must be optional (or handled separately) while the existing required substitutions remain strict.
- Keeping schedule-length constants and adding a consistency test is the right low-risk choice.

### 7. Prerender/page agreement (good)

- The single mechanism (`Core.heroNote` + shared JSON fixture, no Python->Node subprocess) is clear and testable.
- The fixture should be treated as the source of expected strings/values for both suites. For Python, use `summarize`/constructed inputs for projection and `render` for exact hero/description/OG strings; for Node, assert `heroNote` and projection helpers against the same expected values.

### 8. Validate API-sourced fields (good)

- Conditional rules by game state fit the existing data shape (upcoming/missed/played/tentative).
- Minor omission to cover during implementation: upcoming games should also forbid `ot` (and `tentative` makes sense only for played boxscore-derived entries). The "no score or stat keys" rule gets most of this, but being explicit avoids gaps.
- Keeping validation in `always` (even with `--force`) matches the "reject bad data loudly" rationale.

### 9. Small cleanups (good)

- 9a/9b/9c/9d are all scoped well. The retry rules in 9c correctly distinguish retryable 5xx/429/transport/timeout from non-retryable 4xx and JSON decode errors.
- 9d's shared `tests/js/timezones.txt` removes CI/local drift cleanly.

## Ordering

The dependency order is now correct and actionable: 1 → 8 (and 9c after 1), 2 before 5 (with 9b coordinated around 5), and 4 → 7 → 6 with 9a interleaved carefully; 3 and 9d independent.

VERDICT: NO_MAJOR_ISSUES
