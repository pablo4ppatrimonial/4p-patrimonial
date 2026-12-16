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

## Agente de voz (`services/voice`)

Guia de configuração em `docs/voz.md`. Rode `make voice-check` para ver o que falta (não imprime chaves).

| Variável | Obrigatória | Segredo | Padrão | Descrição |
|---|---|---|---|---|
| `LIVEKIT_URL` | sim | não | — | Servidor de mídia. LiveKit Cloud: `wss://<projeto>.livekit.cloud`. |
| `LIVEKIT_API_KEY` | sim | não | — | Chave de API do LiveKit. |
| `LIVEKIT_API_SECRET` | sim | **sim** | — | Segredo da chave de API do LiveKit. |
| `LIVEKIT_SIP_OUTBOUND_TRUNK_ID` | sim | não | — | ID do tronco SIP de saída (`ST_...`), impresso por `make voice-trunk`. |
| `VOICE_TEST_ALLOWED_NUMBERS` | sim, para ligar | não (dado pessoal) | vazio | Telefones que podem receber ligação na Fase 2, separados por vírgula; normalizados para E.164. **Vazio = nenhuma ligação sai.** Conferido no comando que pede a ligação e de novo no worker. |
| `DEEPGRAM_API_KEY` | sim | **sim** | — | Fala para texto (streaming). |
| `DEEPGRAM_MODEL` / `DEEPGRAM_LANGUAGE` | não | não | `nova-3` / `pt-BR` | Modelo e idioma do STT. |
| `ANTHROPIC_API_KEY` | sim | **sim** | — | LLM da conversa (Claude). |
| `VOICE_LLM_MODEL` | não | não | `claude-haiku-5-5` | Modelo da conversa. O raciocínio vai sempre desligado (latência). |
| `VOICE_LLM_EFFORT` | não | não | `low` | `low`, `medium` ou `high`. |
| `VOICE_LLM_MAX_TOKENS` | não | não | `300` | Teto de tokens por resposta. |
| `VOICE_TTS_PROVIDER` | não | não | `cartesia` | `cartesia` ou `elevenlabs`. |
| `CARTESIA_API_KEY` / `CARTESIA_VOICE_ID` | sim, se `cartesia` | chave **sim** | — | Texto para fala. A voz precisa falar português. |
| `CARTESIA_MODEL` | não | não | `sonic-3` | Modelo da Cartesia. |
| `ELEVEN_API_KEY` / `ELEVENLABS_VOICE_ID` | sim, se `elevenlabs` | chave **sim** | — | Texto para fala (ElevenLabs). |
| `ELEVENLABS_MODEL` | não | não | `eleven_flash_v2_5` | Modelo da ElevenLabs. |
| `VOICE_TURN_DETECTION` | não | não | `vad` | Como detectar o fim da fala: `vad` (Silero, local) ou `stt` (Deepgram). Será comparado no spike 2.2. |
| `VOICE_SPIN_SCRIPT_FILE` | não | não | — | Caminho do JSON de um roteiro SPIN **publicado**, exportado de `GET /orgs/{org}/spin-scripts/{id}`. Sem ele, o worker usa o agente de teste. Ver `docs/spin.md`. |
| `VOICE_COMPANY_NAME` | sim, com roteiro | não | — | Empresa em nome de quem o agente liga (aparece na abertura). |
| `VOICE_AGENT_DISPLAY_NAME` | não | não | `a assistente virtual` | Como o agente se apresenta ("Aqui é ..., da empresa"). Ele sempre diz que é uma IA. |
| `VOICE_SILENCE_SECONDS` | não | não | `8` | Segundos de silêncio (ninguém falando) até o agente perguntar se a pessoa ainda está ouvindo (3 a 30). |
| `VOICE_SILENCE_MAX_PROMPTS` | não | não | `1` | Quantos avisos de silêncio antes de desligar (0 a 3; 0 = desliga no primeiro silêncio). |
| `VOICE_INTERRUPTION_MODE` | não | não | `vad` | Como detectar que o lead falou por cima: `vad` (Silero, local) ou `adaptive` (modelo do LiveKit Cloud, ignora "uhum"). |
| `VOICE_INTERRUPTION_MIN_SECONDS` | não | não | `0.5` | Fala mínima para contar como interrupção (0,2 a 2). |
| `VOICE_AMD_ENABLED` | não | não | `true` | Detecta caixa postal, URA e "fora da área" no início da ligação e desliga sem deixar recado. Usa o Deepgram e o Claude da sessão. |
| `VOICE_AMD_TIMEOUT_SECONDS` | não | não | `20` | Quanto tempo o detector de caixa postal fica ativo depois do atendimento (5 a 60). |
| `VOICE_TRANSFER_NUMBER` | não | não | — | Telefone do time (Brasil, E.164) para onde o agente transfere quando o lead pede uma pessoa. Vazio = sem transferência. Exige Call Transfer + PSTN Transfer no tronco Twilio. |
| `VOICE_TRANSFER_RINGING_SECONDS` | não | não | `25` | Quanto tempo a transferência toca no número do time antes de desistir (10 a 60). |
| `VOICE_RINGING_TIMEOUT_SECONDS` | não | não | `30` | Quanto tempo deixa tocar (10 a 80). |
| `VOICE_MAX_CALL_SECONDS` | não | não | `300` | Duração máxima da ligação; o LiveKit desliga ao atingir (30 a 1800). |
| `VOICE_AGENT_NAME` | não | não | `ai-sdr-voice` | Nome do agente no despacho explícito. |
| `SIP_TRUNK_ADDRESS` | só para `make voice-trunk` | não | — | Host de terminação do tronco na operadora (Twilio: `<nome>.pstn.twilio.com`). |
| `SIP_TRUNK_NUMBER` | só para `make voice-trunk` | não | — | Número de origem comprado na operadora (aparece para quem recebe). |
| `SIP_TRUNK_USERNAME` / `SIP_TRUNK_PASSWORD` | só para `make voice-trunk` | senha **sim** | — | Credencial SIP do tronco. Vai para o LiveKit e nunca é impressa. |

## Previstas para as próximas etapas

Ainda **não** são lidas pelo código; entram nesta tabela quando forem implementadas.

| Etapa | Variáveis |
|---|---|
| 2.2 Spike (opcional) | `OPENAI_API_KEY` (comparação com speech-to-speech) |
| 5 Integrações | `META_APP_SECRET`, `META_VERIFY_TOKEN`, `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` |
| Observabilidade | `SENTRY_DSN` |
