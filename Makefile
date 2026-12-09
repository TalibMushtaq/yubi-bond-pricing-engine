IMAGE ?= yubi-bond
TEST_IMAGE ?= yubi-bond-test
# Prefer the local virtualenv when it exists; fall back to python3.
PYTHON ?= $(shell test -x .venv/bin/python && echo .venv/bin/python || echo python3)

.PHONY: run run-local test test-local bench bench-full lint clean api mcp ui smoke-ui

run:
	docker build --target runtime -t $(IMAGE) .
	docker run --rm $(IMAGE)

run-local:
	PYTHONPATH=src $(PYTHON) -m bondengine.cli demo

test:
	docker build --target test -t $(TEST_IMAGE) .
	docker run --rm $(TEST_IMAGE)

test-local:
	PYTHONPATH=src $(PYTHON) -m pytest

bench:
	PYTHONPATH=src $(PYTHON) scripts/bench.py --quick

bench-full:
	PYTHONPATH=src $(PYTHON) scripts/bench.py

lint:
	$(PYTHON) -m ruff check src tests scripts

api:
	PYTHONPATH=src $(PYTHON) -m uvicorn bondengine.api:app --host 127.0.0.1 --port 8000

mcp:
	PYTHONPATH=src $(PYTHON) -m bondengine.mcp_server

ui:
	docker compose up --build

smoke-ui:
	./scripts/smoke_ui.sh

clean:
	rm -rf .pytest_cache .hypothesis .ruff_cache htmlcov
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete
