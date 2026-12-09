# Everyday commands for Gestion des Congés.
#
# Run from v3.0/.  `make help` lists everything.
#
# PYTHON points at the project virtualenv by default. Override it if
# yours lives elsewhere:  make test PYTHON=/path/to/python

PYTHON ?= ../venv/bin/python
RUFF   ?= ../venv/bin/ruff
PIP    ?= ../venv/bin/pip
MANAGE  = $(PYTHON) manage.py
APP     = leave_management

# USE_SQLITE: the production PostgreSQL role has no CREATEDB privilege
# and cannot create a test database. Never set on the server.
TEST_ENV = USE_SQLITE=True

# Values that put settings.py through its production branch, so the
# suite and `check --deploy` see what the VPS will see.
PROD_ENV = DEBUG=False \
           SECRET_KEY=makefile-placeholder-key-not-a-secret-0123456789-abcdefghijklmnopqrstuvwxyz \
           ALLOWED_HOSTS=conge.example.tn \
           CSRF_TRUSTED_ORIGINS=https://conge.example.tn \
           LOG_DIR=/tmp/gestion-conges-logs

.DEFAULT_GOAL := help
.PHONY: help test test-prod test-one lint format format-check check \
        audit run migrations migrate shell emails install clean

help:  ## List the available targets
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "} {printf "  \033[1m%-14s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- tests

test:  ## Run the full test suite (SQLite)
	$(TEST_ENV) $(MANAGE) test $(APP)

test-prod:  ## Run the suite with production settings (DEBUG=False)
	$(TEST_ENV) $(PROD_ENV) $(MANAGE) test $(APP)

test-one:  ## Run one module or test: make test-one T=tests.test_balance
	$(TEST_ENV) $(MANAGE) test $(APP).$(T)

# ----------------------------------------------------------------- lint

lint:  ## Check style and find likely mistakes
	$(RUFF) check .

format:  ## Reformat and apply the safe fixes
	$(RUFF) format .
	$(RUFF) check --fix .

format-check:  ## Fail if anything is unformatted (for CI)
	$(RUFF) format --check .
	$(RUFF) check .

# ------------------------------------------------------------ the app

check:  ## Django deploy checks, with production-like values
	@echo "Two warnings are expected here, W005 and W021 — see"
	@echo "UPGRADE_NOTES_PHASE1.md. Anything else is a real problem."
	@$(TEST_ENV) $(PROD_ENV) $(MANAGE) check --deploy

run:  ## Start the development server
	$(MANAGE) runserver

shell:  ## Open a Django shell
	$(MANAGE) shell

migrations:  ## Fail if a model change has no migration
	$(TEST_ENV) $(MANAGE) makemigrations --check --dry-run

migrate:  ## Apply migrations
	$(MANAGE) migrate

emails:  ## Drain the e-mail outbox once, as the systemd timer does
	$(MANAGE) send_queued_emails --verbosity 2

# --------------------------------------------------------- maintenance

shots:  ## Screenshot every page at 375 and 1280 px, and audit the layout
	$(TEST_ENV) $(PYTHON) scripts/screenshots.py

audit:  ## Scan the pinned dependencies for known vulnerabilities
	../venv/bin/pip-audit -r requirements.txt --progress-spinner off

install:  ## Install runtime and development dependencies
	$(PIP) install -r requirements.txt -r requirements-dev.txt

clean:  ## Remove caches and compiled files
	find . -path ./venv -prune -o -name '__pycache__' -type d -print0 \
		| xargs -0 rm -rf
	rm -rf .ruff_cache
