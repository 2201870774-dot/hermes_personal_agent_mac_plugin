.PHONY: help test test-offline build-web build-app preview-app build-calendar release sync-shared check-privacy clean

SHELL := /bin/zsh
export PATH := /opt/homebrew/bin:/usr/local/bin:$(PATH)
PYTHON ?= python3

help:
	@echo "Péliane · Hermes Agent Companion Pack"
	@echo ""
	@echo "Targets:"
	@echo "  make test            Run full local regression & Hermes plugin validation (scripts/check.sh)"
	@echo "  make test-offline    Run standalone Python unit tests (no Hermes installation required)"
	@echo "  make build-web       Build Dashboard 2.0 offline single-HTML bundle (dashboard/web)"
	@echo "  make build-app       Build macOS native Peliane Growth.app (set OUT=/path to override)"
	@echo "  make preview-app     Build preview .app into /tmp/Peliane Growth Preview.app"
	@echo "  make build-calendar  Build macOS EventKit read-only calendar helper"
	@echo "  make release         Build self-contained Peliane Growth .app + drag-to-Applications .dmg"
	@echo "  make sync-shared     Sync shared/owner.py and shared/tone.py into plugin packages"
	@echo "  make check-privacy   Scan active files for leaked local user paths or secrets"
	@echo "  make clean           Remove Python caches and macOS .DS_Store files"

test:
	@./scripts/check.sh

test-offline:
	@PYTHONPATH="$(PWD)/scripts:$(PWD)" PYTHONDONTWRITEBYTECODE=1 "$(PYTHON)" -c 'import sys, unittest; s = unittest.defaultTestLoader.discover("tests", pattern="test_*.py"); f = unittest.TestSuite([t for g in s for t in g if "test_qq_delivery" not in str(t)]); sys.exit(0 if unittest.TextTestRunner(verbosity=1).run(f).wasSuccessful() else 1)'

build-web:
	@cd dashboard/web && npm run build

build-app:
	@./dashboard/build.sh $(OUT)

preview-app:
	@rm -rf "/tmp/Peliane Growth Preview.app"
	@PELIANE_PREVIEW=1 ./dashboard/build.sh "/tmp/Peliane Growth Preview.app"

build-calendar:
	@./calendar/build.sh

release:
	@chmod +x scripts/package_release.sh
	@./scripts/package_release.sh $(VERSION)

sync-shared:
	@PYTHONPATH="$(PWD)/scripts:$(PWD)" $(PYTHON) -c 'from package_owner import package; package()'

check-privacy:
	@"$(PYTHON)" scripts/check_privacy.py

clean:
	@find . -path './.git' -prune -o -path './archive/ref-artemis' -prune -o -path './dashboard/web/node_modules' -prune -o -name '__pycache__' -type d -exec rm -rf {} +
	@find . -path './.git' -prune -o -path './archive/ref-artemis' -prune -o -path './dashboard/web/node_modules' -prune -o -name '.DS_Store' -type f -delete
	@echo "Cleaned caches."
