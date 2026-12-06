.PHONY: install dev-api dev-web test eval build docker e2e

install:            ## install backend and frontend dependencies
	pip install -r backend/requirements.txt pytest
	cd frontend && npm ci

dev-api:            ## API on http://localhost:8000 (SQLite, SAMPLE data)
	cd backend && python run_app.py

dev-web:            ## web app on http://localhost:5173 (proxies /api to :8000)
	cd frontend && npm run dev

test:               ## backend tests
	cd backend && python -m pytest -q tests

eval:               ## full evaluation on a fresh SAMPLE database → docs/EVALUATION_REPORT.md
	cd backend && python -m app.evaluate --fresh --report ../docs/EVALUATION_REPORT.md --json ../docs/evaluation.json

e2e:                ## browser test of every tab for every role (needs `make dev-api` running on :8000 and `make build`)
	node scripts/e2e_crawl.mjs http://127.0.0.1:8000

build:              ## production web build
	cd frontend && npm run build

docker:             ## all-in-one with Postgres on http://localhost:8000
	docker compose up --build
