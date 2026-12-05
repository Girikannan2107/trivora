.PHONY: install dev-api dev-web test eval build docker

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

build:              ## production web build
	cd frontend && npm run build

docker:             ## all-in-one with Postgres on http://localhost:8000
	docker compose up --build
