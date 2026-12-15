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
| `SUPABASE_AUTH_URL` | sim | não | — | URL do Supabase Auth, que também é o emissor (`iss`) dos tokens. Produção: `https://<ref>.supabase.co/auth/v1`. Local: `http://127.0.0.1:54321/auth/v1`. A API confere cada token com as chaves **públicas** (ES256/RS256) publicadas pelo Auth; nenhum segredo do Supabase fica na API. Projetos ainda com a chave simétrica antiga (HS256) precisam migrar para chaves assimétricas no painel do Supabase (Settings → JWT Keys). |
| `SUPABASE_JWKS_URL` | não | não | `<SUPABASE_AUTH_URL>/.well-known/jwks.json` | Endereço alternativo para buscar as chaves públicas, quando a API não alcança o Auth pela URL do emissor (ex.: de dentro do Docker). |
| `JWKS_CACHE_SECONDS` | não | não | `600` | Por quanto tempo as chaves públicas ficam em cache. Uma chave nova (rotação) é buscada na hora. |
| `APP_PUBLIC_URL` | não | não | `http://localhost:3000` | Endereço do painel web. O link de convite é `<APP_PUBLIC_URL>/convites/aceitar#token=...`. |
| `INVITE_TTL_HOURS` | não | não | `168` | Validade dos convites, em horas (1 a 720). |
| `SECRETS_MASTER_KEYS` | sim em `staging`/`production` | **sim** | — | Chaves mestras da criptografia de credenciais de terceiros, no formato `1:<base64>,2:<base64>` (cada uma com 32 bytes aleatórios). Gere com `uv run python -c "from sdr_api.core.crypto import generate_master_key as g; print(g())"`; `make setup` cria uma no `.env` local. **Perder a chave = perder os segredos**: guarde-a no cofre e em backup separado do banco. Formato inválido impede a API de subir. Rotação em `docs/seguranca.md`. |
| `SECRETS_ACTIVE_KEY_VERSION` | não | não | maior versão | Versão usada para cifrar segredos novos. Útil para incluir uma chave antes de passar a usá-la. |
| `FORWARDED_ALLOW_IPS` | não | não | `127.0.0.1` | Lida pelo uvicorn. IPs ou faixas (CIDR) dos proxies cujo `X-Forwarded-For` é aceito: o painel web e o balanceador de carga. O IP do cliente vai para a auditoria. Nunca use `*` com a API exposta à internet: qualquer um forjaria o IP. |

## Frontend (`apps/web`)

| Variável | Obrigatória | Segredo | Padrão | Descrição |
|---|---|---|---|---|
| `API_INTERNAL_URL` | sim | não | — | URL da API vista pelo servidor Next.js (no Docker: `http://api:8000`). Só usada no servidor, nunca exposta ao navegador. |
| `SUPABASE_URL` | sim | não | — | URL base do Supabase (sem `/auth/v1`). Produção: `https://<ref>.supabase.co`. Local: `http://127.0.0.1:54321` (no Docker: `http://host.docker.internal:54321`). Lida só no servidor: login, cadastro e renovação de sessão passam pelo Next, e o navegador nunca fala direto com o Supabase. |
| `SUPABASE_ANON_KEY` | sim | não | — | Chave pública (anon/publishable) do projeto. Não dá acesso a dados: o schema `sdr` não é exposto pela API REST do Supabase e a API do produto confere cada token. **Nunca** use a `service_role` aqui. |
| `APP_PUBLIC_URL` | não | não | `http://localhost:3000` | Endereço público do painel; usado no link de confirmação de e-mail (`/auth/confirm`). Precisa constar em *Auth → URL Configuration → Redirect URLs* no Supabase. |

## Testes de integração

| Variável | Obrigatória | Segredo | Descrição |
|---|---|---|---|
| `DATABASE_ADMIN_URL` | só para `make test-integration` | sim | Conexão com o papel `postgres`, usada **apenas** pelos testes para criar e remover usuários de teste. A API nunca a lê. |
| `SUPABASE_AUTH_API_URL` | não | não | Onde os testes fazem o cadastro das contas de teste. Padrão: `SUPABASE_AUTH_URL`. |
| `SUPABASE_ANON_KEY` | quando o Auth é acessado pelo gateway (porta 54321) | não | Chave pública local (`supabase status`); o gateway a exige no cadastro. |

## Docker Compose (desenvolvimento)

| Variável | Obrigatória | Descrição |
|---|---|---|
| `DATABASE_URL_DOCKER` | sim | Mesma base de `DATABASE_URL`, mas com o host `host.docker.internal`, para a API em contêiner alcançar o Supabase local. |
| `SUPABASE_ANON_KEY` | sim | Repassada ao contêiner `web` (o `SUPABASE_URL` dele já aponta para `host.docker.internal`). |

## Previstas para as próximas etapas

Ainda **não** são lidas pelo código; entram nesta tabela quando forem implementadas.

| Etapa | Variáveis |
|---|---|
| 2 Voz e telefonia | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `OPENAI_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` |
| 5 Integrações | `META_APP_SECRET`, `META_VERIFY_TOKEN`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` |
| Observabilidade | `SENTRY_DSN` |
