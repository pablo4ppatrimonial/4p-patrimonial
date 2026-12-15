# AI SDR — Intelligent Sales Agent

Plataforma SaaS de SDR com IA que liga para leads, conversa em português usando SPIN Selling, qualifica e entrega oportunidades ao time comercial.

- Arquitetura, comparativos, custos, banco de dados e plano por etapas: [`docs/00-arquitetura-e-plano.md`](docs/00-arquitetura-e-plano.md)
- Variáveis de ambiente: [`docs/env.md`](docs/env.md)
- Banco de dados e isolamento entre empresas: [`docs/database.md`](docs/database.md)

## Status

| Etapa | Situação |
|---|---|
| 1.1 Esqueleto, Docker, variáveis de ambiente, CI | ✅ concluída |
| 1.2 Migrations + RLS + testes de isolamento | ✅ concluída |
| 1.3 Autenticação e multiempresa | ✅ concluída, aguardando validação |
| 1.4 Frontend navegável | próxima |
| 1.5 Auditoria e criptografia de segredos | — |

O que existe hoje: API FastAPI com `/health` (processo vivo) e `/health/ready` (consulta Postgres e Redis de verdade e responde 503 dizendo o que caiu), logs em JSON com `X-Request-ID`, normalização de telefones para E.164 (`packages/sdr_core`), uma página Next.js que mostra o status real do sistema e o **banco completo da plataforma** (31 tabelas no schema `sdr`) com isolamento entre empresas por RLS, provado por testes, e a **API de contas**: login pelo Supabase Auth (tokens conferidos pelas chaves públicas), criação de empresa, convites por link e papéis (owner, admin, manager, seller, viewer). As rotas estão em `/docs` com a API rodando. **Ainda não há telas de produto nem chamadas.**

## Estrutura

```
apps/web/            Next.js 16 (App Router, TypeScript, Tailwind)
services/api/        FastAPI (pacote sdr_api)
packages/sdr_core/   Domínio puro, sem I/O (telefones; depois SPIN, pontuação, compliance)
supabase/            Supabase CLI: Postgres 17 + Auth locais, migrations, seed local e testes pgTAP
infra/docker/        Dockerfiles da API e do web
docker-compose.yml   Redis + API + web
```

## Como rodar

Pré-requisitos: Docker, [uv](https://docs.astral.sh/uv/), Node 22 com pnpm.

```bash
cd ai-sdr
make setup     # dependências + cria .env a partir do .env.example
make db-up     # Supabase local: Postgres em 127.0.0.1:54322, Studio em http://localhost:54323
make up        # Redis + API (http://localhost:8000/docs) + web (http://localhost:3000)
```

Desenvolvimento com recarga automática, fora do Docker: `make api` e `make web` (com o Redis do compose de pé: `docker compose up -d redis`).

## Testes

```bash
make lint              # ruff + eslint + checagem de tipos
make test              # testes unitários
make db-test           # pgTAP: RLS e isolamento entre empresas (exige make db-up)
make test-integration  # API contra Postgres e Redis reais (exige make db-up e Redis)
```

O CI (`.github/workflows/ai-sdr-ci.yml`) roda lint, testes unitários, sobe o Supabase com as migrations, roda os testes pgTAP, os testes de integração com o papel `sdr_api`, o build do web e o das duas imagens Docker.
