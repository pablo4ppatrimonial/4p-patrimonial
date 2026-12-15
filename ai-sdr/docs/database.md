# Banco de dados e isolamento entre empresas

## Onde está

- Migrations: `supabase/migrations/` (aplicadas em ordem pela Supabase CLI)
- Seed **somente local**: `supabase/seed.sql`
- Testes do banco (pgTAP): `supabase/tests/database/`
- Esquema completo comentado: as próprias migrations; visão geral em `00-arquitetura-e-plano.md` §7

## Como o isolamento funciona

1. **Schema próprio `sdr`.** As tabelas não ficam em `public`, então a API REST automática do Supabase (PostgREST) e as chaves `anon`/`authenticated` não enxergam nada. Um teste garante isso.
2. **Papel `sdr_api` sem `BYPASSRLS`.** A API e os workers conectam com ele. Nem a API consegue ignorar as regras.
3. **Contexto por transação.** Antes de qualquer consulta de negócio a API chama `tenant_transaction(engine, org_id=..., user_id=...)` (`services/api/sdr_api/core/db.py`), que define `app.org_id` e `app.user_id` **só para aquela transação**. Uma conexão reaproveitada do pool não herda o contexto anterior (testado).
4. **RLS forçado em todas as tabelas.** A política `tenant_isolation` só libera linhas com `org_id = sdr.current_org_id()`. Sem empresa ativa, nada aparece e nada é gravado (falha fechada).
5. **Chaves estrangeiras compostas `(org_id, id)`.** Uma chamada da empresa A não consegue apontar para um lead da empresa B, nem um lead pode ter como responsável alguém que não é membro da empresa. Isso fecha a brecha das checagens de chave estrangeira, que no Postgres não passam pelo RLS.
6. **Trilhas imutáveis.** `audit_logs` e `usage_ledger` aceitam só inserção. Desde a etapa 1.5, `audit_logs` é preenchida por **gatilhos** (`sdr.audit_row_change`) nas tabelas sensíveis, e `secrets` só aceita o envelope cifrado. Detalhes em [`seguranca.md`](seguranca.md).
7. **Criação de empresa** só pela função `sdr.create_organization(nome, slug)`, que exige usuário autenticado e o torna `owner`.

Exceções documentadas nas políticas: `organizations`, `memberships` e `profiles` (o usuário vê as próprias empresas e associações para escolher a empresa ativa), `plans` (catálogo de leitura) e `suppression_list` (o bloqueio global, `org_id` nulo, vale para todas as empresas e só é gravado pela equipe da plataforma).

**Entrada na empresa (Etapa 1.3):** requisições de usuários nunca definem `app.org_id` diretamente. A API chama `sdr.enter_org(org_id)` (via `member_transaction` em `sdr_api/core/db.py`). Essa função confere, na mesma transação, se o usuário de `app.user_id` é membro da empresa. Só então define `app.org_id` e devolve o papel dele. Se ele não for membro ou a empresa não existir, a função dá o mesmo erro (`42501`), e a API responde 404. Assim a resposta não revela quais empresas existem. `tenant_transaction` (definir a empresa direto) fica só para processos do sistema.

**Atenção ao consultar `memberships`:** o RLS também mostra ao usuário as próprias associações em **outras** empresas, porque ele precisa listá-las para escolher a empresa ativa. Toda consulta de membros da empresa ativa filtra `org_id = sdr.current_org_id()`.

**Convites:** só o hash SHA-256 do token fica em `sdr.invitations`. O token aparece uma única vez, no link devolvido ao criar o convite. `sdr.accept_invitation(token)` roda como dono da função, porque o convidado ainda não é membro. Ela exige e-mail confirmado no Auth e igual ao do convite, recusa convite vencido, revogado ou já usado, e cria a associação com o papel do convite. Ninguém é convidado como `owner`: vira-se owner por promoção de outro owner.

**Papéis:** owner e admin gerenciam membros e convites; só owner mexe em owners (`sdr_api/orgs/permissions.py`). O banco impede, com um gatilho, que a empresa fique sem nenhum owner (rebaixar ou remover o último dá erro `23514`, e a API responde 409).

## Checklist para criar uma tabela nova

1. Coloque no schema `sdr`, com `org_id uuid not null` (se pertence a uma empresa).
2. Referências a outras tabelas de empresa: `foreign key (org_id, x_id) references sdr.x (org_id, id)`; a tabela referenciada precisa de `unique (org_id, id)`.
3. Na mesma migration: `enable` + `force row level security`, a política `tenant_isolation` para `sdr_api` e os `grant`s necessários.
4. `make db-test`. O teste `01_rls_cobertura.sql` falha se algum desses passos faltar.

## Produção

- Use um projeto Supabase **separado** de qualquer outro produto.
- Aplique as migrations com `supabase db push` (ou pipeline equivalente).
- Defina a senha do papel uma única vez, pelo SQL Editor, com um valor gerado e guardado no cofre de segredos:
  `alter role sdr_api with password '<senha forte>';`
- `DATABASE_URL` da API usa `sdr_api`, nunca `postgres` nem a `service_role`.
- Confira em *Settings → API* que o schema `sdr` **não** está na lista de schemas expostos.

## Comandos

```bash
make db-up      # sobe o Supabase local e aplica migrations + seed
make db-reset   # recria o banco do zero (apaga dados locais)
make db-test    # testes pgTAP de RLS e isolamento
make test-integration  # testes da API contra o banco real, com o papel sdr_api
```
