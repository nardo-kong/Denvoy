SHELL := /bin/sh
COMPOSE := docker compose
NETWORK := denvoy_default

.PHONY: help up down logs ps seed smoke test test-down e2e backup restore icons vapid

help:
	@echo "make up        build and start the stack"
	@echo "make seed      load development demo data"
	@echo "make smoke     run the API smoke script through Nginx"
	@echo "make test      run backend integration tests against compose Postgres"
	@echo "make logs      tail api and worker logs"
	@echo "make backup    dump the database to ./backups"

up:
	$(COMPOSE) up -d --build
	$(COMPOSE) ps

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100 api worker

ps:
	$(COMPOSE) ps

seed:
	$(COMPOSE) exec api python -m app.seed

smoke:
	$(COMPOSE) exec api python -m scripts.smoke http://web
	$(COMPOSE) exec api python -m scripts.echo_demo http://web

test:
	docker compose -p denvoy-test -f docker-compose.test.yml up -d --wait
	docker run --rm --network denvoy-test_default -v "$$(pwd)":/repo -w /repo/backend \
	  -e TEST_DATABASE_URL="postgresql+psycopg://denvoy_test@db-test:5432/messenger_test" \
	  python:3.12-slim sh -c "python -m venv /tmp/v && /tmp/v/bin/pip install -q -r requirements.txt -r requirements-dev.txt && /tmp/v/bin/pytest -q"

test-down:
	docker compose -p denvoy-test -f docker-compose.test.yml down -v

e2e:
	@set -a; . ./.env; set +a; \
	docker run --rm --network $(NETWORK) -v "$$(pwd)":/repo -w /repo/e2e \
	  -e E2E_SEED_PASSWORD="$${SEED_PASSWORD}" \
	  -e E2E_SINGLE_TENANT="$${E2E_SINGLE_TENANT:-true}" \
	  -e PLAYWRIGHT_BASE_URL="$${E2E_BASE_URL:-https://wmhotel.tail05ae80.ts.net}" \
	  node:22-bookworm sh -c "npm install --no-audit --no-fund && npx playwright install --with-deps chromium && npx playwright test"

backup:
	./deployment/backup.sh

restore:
	@echo "usage: ./deployment/restore.sh backups/<dump>"

icons:
	python3 backend/scripts/make_icons.py

vapid:
	$(COMPOSE) run --rm api python -m app.tools.gen_vapid
