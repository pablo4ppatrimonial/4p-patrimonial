# Atalhos de desenvolvimento do AI SDR. Requer: Docker, uv, pnpm (Node 22).
SUPABASE := pnpm dlx supabase@3

.PHONY: setup secrets-rotate db-up db-down db-status db-reset db-test up down logs api web lint test test-integration check

setup:            ## Instala dependências Python e Node e cria o .env
	uv sync
	cd apps/web && pnpm install
	test -f .env || cp .env.example .env
	test -f apps/web/.env.local || cp apps/web/.env.example apps/web/.env.local
	uv run python infra/scripts/ensure_master_key.py .env

secrets-rotate:   ## Recifra os segredos com a chave mestra ativa (ver docs/seguranca.md)
	uv run --env-file .env python -m sdr_api.secrets.rotate

db-up:            ## Sobe o Supabase local (Postgres 17 + Auth + Studio)
	$(SUPABASE) start

db-down:
	$(SUPABASE) stop

db-status:
	$(SUPABASE) status

db-reset:         ## Recria o banco local do zero (migrations + seed). Apaga dados locais.
	$(SUPABASE) db reset

db-test:          ## Testes pgTAP de RLS e isolamento entre empresas
	$(SUPABASE) test db

up:               ## Sobe Redis, API e web em contêineres
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api web

api:              ## API com recarga automática (fora do Docker)
	uv run --env-file .env uvicorn sdr_api.main:create_app --factory --reload --port 8000 --no-access-log

web:              ## Frontend em modo desenvolvimento (fora do Docker)
	cd apps/web && pnpm dev

lint:
	uv run ruff check .
	uv run ruff format --check .
	cd apps/web && pnpm lint && pnpm typecheck

test:             ## Testes unitários (sem dependências externas)
	uv run pytest -m "not integration"

test-integration: ## Testes com Postgres, Redis e Supabase Auth reais (rode db-up e up antes)
	$(SUPABASE) status -o env | grep '^ANON_KEY=' | sed 's/^ANON_KEY=/SUPABASE_ANON_KEY=/' > .env.test.local
	uv run --env-file .env --env-file .env.test.local pytest -m integration

check: lint test db-test
