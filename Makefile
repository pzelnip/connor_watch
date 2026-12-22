# Common tasks. Each target just calls the script that does the work, so it
# behaves exactly the same as running that script by hand.

.PHONY: help test smoke lint run preview build timelapse clean

# ruff runs from uv's tool cache, or pipx's, so it's never a project dependency.
RUFF_VERSION = 0.17.7
RUFF = $(shell command -v uv >/dev/null 2>&1 && echo "uvx ruff@$(RUFF_VERSION)" || echo "pipx run ruff==$(RUFF_VERSION)")

# The default target, so plain `make` lists what's available.
help:
	@echo "Targets:"
	@echo "  make test   Run the Python and JavaScript tests"
	@echo "  make smoke  Test the page in a real browser (needs uv)"
	@echo "  make lint   Lint the shell scripts (shellcheck) and Python (ruff)"
	@echo "  make run    Serve docs/ locally and open it in a browser"
	@echo "  make preview  Serve a deploy-like build of docs/ on port 9298"
	@echo "  make build DIR=...  Apply the deploy transforms to DIR in place"
	@echo "  make timelapse  Render a video of the site through its history"
	@echo "  make clean  Remove caches and other temporary files"

test:
	./run_tests.sh

# Not part of `make test`, which needs no packages. Playwright runs from uv's
# cache, so it's never a project dependency. It's pinned because each version
# drives its own build of Chromium. CI sets SMOKE_INSTALL_FLAGS=--with-deps,
# to install the system libraries Chromium needs too.
PLAYWRIGHT_VERSION = 1.66.1
SMOKE_UV = uv run --no-project --with playwright==$(PLAYWRIGHT_VERSION)
SMOKE_INSTALL_FLAGS =
smoke:
	$(SMOKE_UV) playwright install $(SMOKE_INSTALL_FLAGS) chromium
	$(SMOKE_UV) tests/smoke/smoke_page.py -v

# The paths are explicit so .venv/, docs/ and lighthouse-reports/ are never
# scanned. CI runs this target, so it's the one definition of linting.
lint:
	shellcheck -s sh update.sh run_tests.sh dev_server.sh scripts/*.sh
	$(RUFF) check scrape.py prerender.py scripts/timelapse.py tests/

run:
	./dev_server.sh

preview:
	./scripts/preview.sh

build:
	@test -n "$(DIR)" || { echo "usage: make build DIR=path/to/copy-of-docs" >&2; exit 2; }
	./scripts/build.sh "$(DIR)"

# Its packages run from uv's cache, so they're never project dependencies.
# The video and its screenshot cache go in .timelapse/ (gitignored); a rerun
# only screenshots commits it hasn't seen before.
TIMELAPSE_UV = uv run --no-project --with playwright --with imageio-ffmpeg --with pillow
timelapse:
	$(TIMELAPSE_UV) playwright install chromium
	$(TIMELAPSE_UV) scripts/timelapse.py

# Leaves .update-failing alone: update.sh uses it to remember whether it has
# already posted a Slack alert, so removing it would cause a duplicate alert.
# Leaves .update.lock/ alone too: it's how a running update.sh keeps a second
# run from starting.
clean:
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete
	find . -name '.DS_Store' -delete
