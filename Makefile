# Common tasks. Each target just calls the script that does the work, so it
# behaves exactly the same as running that script by hand.

.PHONY: help test run preview build clean

# The default target, so plain `make` lists what's available.
help:
	@echo "Targets:"
	@echo "  make test   Run the Python and JavaScript tests"
	@echo "  make run    Serve docs/ locally and open it in a browser"
	@echo "  make preview  Serve a deploy-like build of docs/ on port 9298"
	@echo "  make build DIR=...  Apply the deploy transforms to DIR in place"
	@echo "  make clean  Remove caches and other temporary files"

test:
	./run_tests.sh

run:
	./dev_server.sh

preview:
	./scripts/preview.sh

build:
	@test -n "$(DIR)" || { echo "usage: make build DIR=path/to/copy-of-docs" >&2; exit 2; }
	./scripts/build.sh "$(DIR)"

# Leaves .update-failing alone: update.sh uses it to remember whether it has
# already posted a Slack alert, so removing it would cause a duplicate alert.
# Leaves .update.lock/ alone too: it's how a running update.sh keeps a second
# run from starting.
clean:
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete
	find . -name '.DS_Store' -delete
