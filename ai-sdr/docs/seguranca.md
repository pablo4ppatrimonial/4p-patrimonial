# Segurança: auditoria, segredos e logs (etapa 1.5)

## Trilha de auditoria

**O que é registrado.** Toda inclusão, alteração e exclusão nestas tabelas gera uma linha em `sdr.audit_logs`:

| Tabela | Por quê |
|---|---|
| `organizations`, `memberships`, `invitations`, `subscriptions` | Quem entrou, saiu, mudou de papel, convidou ou mudou o plano |
| `secrets` | Credenciais cadastradas, trocadas, recifradas ou removidas (**nunca o valor**) |
| `integrations`, `telephony_accounts`, `phone_numbers`, `outbound_webhooks` | Conexões com terceiros e números usados nas ligações |
| `calling_policies` | Horários, limite de tentativas e gravação de chamadas (regras de não incomodar) |
| `suppression_list`, `lead_consents` | Bloqueios e consentimentos: base legal das ligações (LGPD) |

**Como.** O registro é feito por um gatilho no banco (`sdr.audit_row_change`, migration `20261216120000_auditoria_e_segredos.sql`), não pela aplicação. Por isso nenhum caminho escapa: rota da API, função do banco (aceite de convite, criação de empresa), worker ou correção manual por SQL.

Cada linha guarda:

| Campo | Conteúdo |
|---|---|
| `action` | `<tabela>.<insert/update/delete>` |
| `actor_type` / `actor_user_id` | `user` com o id de quem fez, ou `system` para processos sem usuário |
| `diff` | `novo` (inclusão), `anterior` (exclusão) ou `alteracoes` com `de`/`para` só dos campos que mudaram |
| `ip` | IP do cliente (ver "IP do cliente" abaixo) |
| `request_id` | O mesmo `X-Request-ID` da resposta e dos logs: liga a ação ao log da requisição |

- Um update que não muda nada não gera linha.
- Colunas sensíveis nunca entram no `diff`: o texto cifrado dos segredos, o hash do token de convite e as evidências de consentimento. Quando só elas mudam, o diff diz `campos_protegidos: alterados`.
- Excluir uma empresa gera uma única linha (com o id em `diff.empresa`), não uma por registro apagado em cascata.

**Imutável.** O papel da API (`sdr_api`) não tem `UPDATE` nem `DELETE` em `audit_logs` e não grava linhas de outra empresa (RLS). Os testes pgTAP (`supabase/tests/database/04_auditoria_e_segredos.sql`) provam isso.

**Quem lê.** Só proprietário e administrador, pela rota `GET /orgs/{id}/audit-logs` (paginada com `before_id`) e pela página **Auditoria** do painel.

**Fora daqui:** login, logout e troca de senha ficam no log de auditoria do próprio Supabase Auth (`auth.audit_log_entries`). Quando uma empresa é excluída, suas linhas de auditoria ficam com `org_id` nulo.

### IP do cliente

O caminho é navegador → (balanceador) → painel Next → API.

- O painel repassa o `X-Forwarded-For` que recebeu.
- A API (uvicorn) só aceita esse cabeçalho de quem estiver em `FORWARDED_ALLOW_IPS`. Ela usa o endereço mais à direita que não seja de um proxy confiável.

Em produção:

1. O painel precisa ficar atrás de um proxy que acrescente o IP real ao `X-Forwarded-For` (Vercel, nginx, balanceador de nuvem). Exposto direto, o Next repassa o cabeçalho que o próprio cliente mandar, e o IP pode ser forjado.
2. `FORWARDED_ALLOW_IPS` na API lista só os IPs ou faixas do painel e do balanceador.

## Segredos de integrações (criptografia de envelope)

Tokens de telefonia, CRM, Meta e Google nunca ficam em texto puro: a tabela `sdr.secrets` guarda só um envelope cifrado.

- **Algoritmo:** AES-256-GCM, pela biblioteca `cryptography`. O código está em `services/api/sdr_api/core/crypto.py`.
- **Envelope:** cada segredo tem a própria chave de dados (DEK) aleatória. A DEK é cifrada pela **chave mestra** (KEK), que fica fora do banco (`SECRETS_MASTER_KEYS`). Quem tiver o banco, um backup ou um dump não lê nada.
- **Amarração:** as duas cifragens usam empresa + id + tipo do segredo como dado associado. Um envelope copiado para outra linha, outra empresa ou outro tipo não abre (testado). Adulterar 1 bit também faz a abertura falhar.
- **Garantia no banco:** uma restrição recusa qualquer valor que não tenha o formato do envelope. Gravar um token em texto puro por engano falha no próprio Postgres.
- **Uso:** `SecretStore` (`sdr_api/secrets/store.py`) dentro da transação da empresa: `create`, `reveal`, `replace`, `delete`. Nenhuma rota devolve o valor; ele só existe na memória do processo que vai usá-lo (ex.: o worker que abre a chamada, na Fase 2).
- **Auditoria:** cadastro, troca e remoção aparecem na trilha, com o tipo e sem o valor.

### Rotação da chave mestra

1. Gere uma chave nova:
   `uv run python -c "from sdr_api.core.crypto import generate_master_key as g; print(g())"`
2. Acrescente-a mantendo a antiga, `SECRETS_MASTER_KEYS=1:<antiga>,2:<nova>`, e reinicie API e workers. Daí em diante tudo é cifrado com a versão 2. Cada segredo antigo é recifrado automaticamente na próxima leitura.
3. Rode `make secrets-rotate` (`python -m sdr_api.secrets.rotate`). Ele recifra o resto, empresa por empresa, e responde algo como `{"active_version": 2, "rewrapped": N, "organizations_pending": 0}`.
4. Com `organizations_pending: 0`, retire a versão 1 da variável e reinicie.

Só a DEK é recifrada: o valor não muda e não aparece em claro nos logs. Se uma chave mestra vazar, faça a rotação **e** troque as credenciais nos provedores, porque quem tinha a chave antiga e uma cópia do banco consegue abrir os envelopes antigos.

### Guarda da chave

- Produção: no cofre de segredos da hospedagem, com backup **separado** do backup do banco. Perder a chave = perder todos os segredos (as empresas teriam de cadastrá-los de novo).
- A API não sobe em `staging`/`production` sem a chave nem com uma chave mal formada.
- A chave nunca aparece em logs nem no `repr` da configuração.

## Logs

- JSON, uma linha por evento, com `request_id` (`sdr_api/core/logging.py`).
- Campos com nomes sensíveis (`password`, `senha`, `secret`, `token`, `authorization`, `api_key`, `cookie`, `ciphertext`...) são trocados por `[redigido]` em qualquer nível, mesmo se alguém os passar em `extra=` por engano. Os testes estão em `tests/test_logging.py`.
- O corpo das requisições não é registrado.
