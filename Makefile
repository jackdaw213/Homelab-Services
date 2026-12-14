# Gate: run before every commit (the pre-commit hook runs it too).
SHELL := /bin/bash
SH := $(shell git ls-files '*.sh') deploy/backup.sh deploy/restore.sh
PY := $(shell git ls-files '*.py') deploy/install.py deploy/tests/test_deploy.py

.PHONY: check
check:
	shellcheck $(sort $(SH))
	python3 -m py_compile $(sort $(PY))
	python3 -m pytest -q deploy/tests
	@for f in */docker-compose.yml; do \
		d=$${f%/*}; \
		(cd $$d && docker compose config -q 2>&1 | grep -v 'variable is not set' ; exit $${PIPESTATUS[0]}) \
			|| { echo "compose config failed: $$d"; exit 1; }; \
	done; echo "compose files OK"
