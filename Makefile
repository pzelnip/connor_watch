# Common tasks. Each target just calls the script that does the work, so it
# behaves exactly the same as running that script by hand.

.PHONY: help test run clean

# The default target, so plain `make` lists what's available.
help:
	@echo "Targets:"
	@echo "  make test   Run the Python and JavaScript tests"
	@echo "  make run    Serve docs/ locally and open it in a browser"
	@echo "  make clean  Remove caches and other temporary files"

test:
	./run_tests.sh

run:
	./dev_server.sh

# Leaves .update-failing alone: update.sh uses it to remember whether it has
# already posted a Slack alert, so removing it would cause a duplicate alert.
clean:
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete
	find . -name '.DS_Store' -delete
