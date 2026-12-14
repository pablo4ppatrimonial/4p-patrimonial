# AI SDR — Intelligent Sales Agent

Plataforma SaaS de SDR com IA que liga para leads, conversa em português usando SPIN Selling, qualifica e entrega oportunidades ao time comercial.

- Arquitetura, comparativos, custos, banco de dados e plano por etapas: [`docs/00-arquitetura-e-plano.md`](docs/00-arquitetura-e-plano.md)
- Variáveis de ambiente: [`docs/env.md`](docs/env.md)

## Status

| Etapa | Situação |
|---|---|
| 1.1 Esqueleto, Docker, variáveis de ambiente, CI | ✅ concluída, aguardando validação |
| 1.2 Migrations + RLS + testes de isolamento | próxima |
| 1.3 Autenticação e multiempresa | — |
| 1.4 Frontend navegável | — |
| 1.5 Auditoria e criptografia de segredos | — |

O que existe hoje: API FastAPI com `/health` (processo vivo) e `/health/ready` (consulta Postgres e Redis de verdade e responde 503 dizendo o que caiu), logs em JSON com `X-Request-ID`, normalização de telefones para E.164 (`packages/sdr_core`) e uma página Next.js que mostra o status real do sistema. **Ainda não há telas de produto, autenticação nem chamadas.**

## Estrutura

```
apps/web/            Next.js 16 (App Router, TypeScript, Tailwind)
services/api/        FastAPI (pacote sdr_api)
packages/sdr_core/   Domínio puro, sem I/O (telefones; depois SPIN, pontuação, compliance)
supabase/            Supabase CLI: Postgres 17 + Auth locais, migrations (Etapa 1.2)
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
make test-integration  # exige make db-up e Redis rodando
```

O CI (`.github/workflows/ai-sdr-ci.yml`) roda lint, testes unitários, testes de integração com Postgres e Redis reais, build do web e build das duas imagens Docker.
