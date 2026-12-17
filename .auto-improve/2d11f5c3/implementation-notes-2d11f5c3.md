# Implementation notes (2d11f5c3)

All five numbered items landed, one commit each, in order 1 → 5. Nothing was
dropped. `make test` and `make lint` passed before each commit.

Deviations from the plan:

- **Item 2:** `function_source` in `tests/test_page.py` only matched top-level
  functions (2-space indent). `showAt` is nested in `renderPaceChart`'s
  `draw()` (6-space indent), so `function_source` gained an `indent`
  parameter (default 2), and the test calls `function_source(page, "showAt",
  indent=6)`.
- **Item 5:** Naming every ignored path in the `.gitignore` row would have
  made the Files table's second column about twice as wide. The row says
  "Ignores local-only files (listed below the table)", and a sentence under the
  table names each one (`.update-failing`, `.update.lock/`, `__pycache__/`,
  `.venv/`, `lighthouse-reports/`, `.vscode/settings.json`).

Not done (needs a browser): the by-hand checks in each item's "Verify"
section (VoiceOver, the reload after editing `games.json`, hovering to games
83 and 84). Item 4's negative check was done: renaming one `HISTORY` logo and
one `TEAMS` key each failed exactly the matching test, naming the missing
file. Both edits were reverted.
