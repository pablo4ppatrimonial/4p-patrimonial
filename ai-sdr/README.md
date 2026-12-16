# AI SDR — Intelligent Sales Agent

Plataforma SaaS de SDR com IA que liga para leads, conversa em português usando SPIN Selling, qualifica e entrega oportunidades ao time comercial.

- Arquitetura, comparativos, custos, banco de dados e plano por etapas: [`docs/00-arquitetura-e-plano.md`](docs/00-arquitetura-e-plano.md)
- Variáveis de ambiente: [`docs/env.md`](docs/env.md)
- Banco de dados e isolamento entre empresas: [`docs/database.md`](docs/database.md)
- Painel web (login, rotas, permissões): [`docs/web.md`](docs/web.md)
- Segurança (auditoria, segredos cifrados, rotação de chave, logs): [`docs/seguranca.md`](docs/seguranca.md)
- Fase 2, comparativo de provedores de voz e telefonia (custo e latência): [`docs/fase2-provedores-voz.md`](docs/fase2-provedores-voz.md)
- Regras de compliance antes de discar (horário, feriados, bloqueios, tentativas, créditos): [`docs/compliance.md`](docs/compliance.md)
- Agente de voz: configuração, contas e primeira ligação: [`docs/voz.md`](docs/voz.md); decisão do pipeline: [`docs/adr/0001-pipeline-de-voz.md`](docs/adr/0001-pipeline-de-voz.md)

## Status

| Etapa | Situação |
|---|---|
| 1.1 Esqueleto, Docker, variáveis de ambiente, CI | ✅ concluída |
| 1.2 Migrations + RLS + testes de isolamento | ✅ concluída |
| 1.3 Autenticação e multiempresa | ✅ concluída |
| 1.4 Frontend navegável | ✅ concluída |
| 1.5 Auditoria e criptografia de segredos | ✅ concluída, aguardando validação |
| 2.0 Comparativo de provedores | ✅ concluído; opção C escolhida |
| 2.6 Pré-checagens de compliance | ✅ motor de regras com testes de cada bloqueio; aplicado na ligação de teste. Os fatos de leads reais virão do banco com a fila de discagem |
| 2.4 Roteiro SPIN | ✅ editor com versões (rascunho, publicada imutável), API, e agente que rastreia a cobertura SPIN durante a ligação (`docs/spin.md`). Falta testar numa conversa real |
| 2.3 Comportamento na ligação | ✅ abertura (IA + transcrição), interrupção, silêncio, encerramento e opt-out falado (ferramenta + detector em código), testados na sessão do LiveKit; script de conversa contra o Claude real pronto, **falta rodar com a chave** (ver `docs/voz.md`) |
| 2.5 Caixa postal e transferência | ✅ detecção de caixa postal/URA (AMD do LiveKit + frases em código, desliga sem recado) e transferência para um número do time com volta à conversa se falhar; testados sem rede. **Falta validar com ligações reais** em cada operadora e configurar o REFER na Twilio |
| 2.1 LiveKit + SIP + 1ª ligação real | código pronto e testado contra servidor LiveKit local; **falta a ligação real**, que depende das contas (ver `docs/voz.md`) |

O que existe hoje: API FastAPI com `/health` (processo vivo) e `/health/ready` (consulta Postgres e Redis de verdade e responde 503 dizendo o que caiu), logs em JSON com `X-Request-ID`, normalização de telefones para E.164 (`packages/sdr_core`), uma página Next.js que mostra o status real do sistema e o **banco completo da plataforma** (31 tabelas no schema `sdr`) com isolamento entre empresas por RLS, provado por testes, e a **API de contas**: login pelo Supabase Auth (tokens conferidos pelas chaves públicas), criação de empresa, convites por link e papéis (owner, admin, manager, seller, viewer). As rotas estão em `/docs` com a API rodando. E o **painel web**: cadastro e login, criação de empresa, troca entre empresas, gestão da equipe (convite por link, aceite, troca de papel, remoção) as listas de leads, campanhas, ligações e agentes lidas da API, que hoje aparecem vazias, e o **editor de roteiros SPIN** com versões. Toda ação sensível fica numa **trilha de auditoria** gravada pelo próprio banco (página Auditoria), e as credenciais de terceiros são guardadas **cifradas** (AES-256-GCM com chave mestra fora do banco e rotação). O **agente de voz** (`services/voice`) já está escrito: disca por SIP pelo LiveKit, conversa em cascata (Deepgram, Claude Haiku 5.5, Cartesia/ElevenLabs) e só liga para telefones autorizados do time. **Nenhuma ligação real foi feita ainda**: isso depende das contas da Twilio, LiveKit e provedores de IA.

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
make setup     # dependências + cria .env e apps/web/.env.local a partir dos exemplos
make db-up     # Supabase local: Postgres em 127.0.0.1:54322, Studio em http://localhost:54323
# copie o ANON_KEY de `pnpm dlx supabase@3 status -o env` para SUPABASE_ANON_KEY
# no .env e no apps/web/.env.local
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
