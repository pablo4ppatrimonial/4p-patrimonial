# Variáveis de ambiente

Fonte da verdade das variáveis de cada serviço. Toda variável nova entra aqui **no mesmo commit** em que passa a ser lida pelo código.

Convenções:
- **Obrigatória**: o serviço não sobe sem ela (falha na inicialização com mensagem clara).
- **Segredo**: nunca vai para o Git, logs ou respostas de API. Em produção, fica no cofre de segredos da hospedagem.

## API (`services/api`)

| Variável | Obrigatória | Segredo | Padrão | Descrição |
|---|---|---|---|---|
| `DATABASE_URL` | sim | sim | — | Conexão Postgres com o papel **`sdr_api`** (sem `BYPASSRLS`; ver `docs/database.md`). Aceita `postgresql://...`; a API usa o driver `asyncpg`. Nunca use `postgres` nem a `service_role`. |
| `REDIS_URL` | sim | sim (produção) | — | Conexão Redis (filas e rate limit). |
| `APP_ENV` | não | não | `development` | `development`, `test`, `staging` ou `production`. Em `production` a documentação interativa (`/docs`) é desligada. |
| `LOG_LEVEL` | não | não | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Logs saem em JSON, uma linha por evento. |
| `CORS_ALLOWED_ORIGINS` | não | não | `http://localhost:3000` | Origens do navegador autorizadas, separadas por vírgula. |
| `HEALTH_CHECK_TIMEOUT_SECONDS` | não | não | `2` | Tempo máximo de cada verificação em `/health/ready`. |

## Frontend (`apps/web`)

| Variável | Obrigatória | Segredo | Padrão | Descrição |
|---|---|---|---|---|
| `API_INTERNAL_URL` | sim | não | — | URL da API vista pelo servidor Next.js (no Docker: `http://api:8000`). Só usada no servidor, nunca exposta ao navegador. |

## Testes de integração

| Variável | Obrigatória | Segredo | Descrição |
|---|---|---|---|
| `DATABASE_ADMIN_URL` | só para `make test-integration` | sim | Conexão com o papel `postgres`, usada **apenas** pelos testes para criar e remover usuários de teste. A API nunca a lê. |

## Docker Compose (desenvolvimento)

| Variável | Obrigatória | Descrição |
|---|---|---|
| `DATABASE_URL_DOCKER` | sim | Mesma base de `DATABASE_URL`, mas com o host `host.docker.internal`, para a API em contêiner alcançar o Supabase local. |

## Previstas para as próximas etapas

Ainda **não** são lidas pelo código; entram nesta tabela quando forem implementadas.

| Etapa | Variáveis |
|---|---|
| 1.3 Autenticação | `SUPABASE_URL`, `SUPABASE_JWT_SECRET` (ou JWKS), `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| 1.5 Segredos | `SECRETS_MASTER_KEY` |
| 2 Voz e telefonia | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `OPENAI_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` |
| 5 Integrações | `META_APP_SECRET`, `META_VERIFY_TOKEN`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` |
| Observabilidade | `SENTRY_DSN` |
