-- =============================================================================
-- AI SDR · Migration 5/5 · Row Level Security e permissões.
--
-- Regra geral: toda tabela do schema `sdr` tem RLS ativo e FORÇADO (vale até
-- para o dono da tabela). Tabelas com `org_id` recebem a política
-- `tenant_isolation`: só a empresa ativa (`app.org_id`) é visível e gravável.
-- O teste supabase/tests/database/01_rls_cobertura.sql falha se uma tabela nova
-- for criada sem RLS ou sem política.
-- =============================================================================

-- RLS ligado e forçado em todas as tabelas do schema.
do $$
declare
  t record;
begin
  for t in select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
           where n.nspname = 'sdr' and c.relkind = 'r'
  loop
    execute format('alter table sdr.%I enable row level security', t.relname);
    execute format('alter table sdr.%I force row level security', t.relname);
  end loop;
end
$$;

-- Política padrão de isolamento para as tabelas de empresa "simples".
do $$
declare
  t text;
begin
  foreach t in array array[
    'subscriptions', 'usage_ledger', 'secrets', 'audit_logs',
    'telephony_accounts', 'phone_numbers', 'spin_scripts', 'qualification_configs',
    'calling_policies', 'agents', 'campaigns', 'leads', 'lead_consents', 'calls',
    'call_events', 'transcript_segments', 'call_recordings', 'call_analyses', 'qa_reviews',
    'handoffs', 'meetings', 'follow_up_tasks', 'integrations', 'outbound_webhooks',
    'webhook_deliveries'
  ]
  loop
    execute format(
      'create policy tenant_isolation on sdr.%I for all to sdr_api
         using (org_id = sdr.current_org_id())
         with check (org_id = sdr.current_org_id())', t);
  end loop;
end
$$;

-- Empresas: o usuário vê a empresa ativa e as empresas das quais é membro
-- (para o seletor de empresa). Só altera a empresa ativa. Criação apenas via
-- sdr.create_organization(); exclusão não é permitida à API.
create policy org_select on sdr.organizations for select to sdr_api
  using (
    id = sdr.current_org_id()
    or exists (select 1 from sdr.memberships m
               where m.org_id = organizations.id and m.user_id = sdr.current_user_id())
  );
create policy org_update on sdr.organizations for update to sdr_api
  using (id = sdr.current_org_id())
  with check (id = sdr.current_org_id());

-- Associações: visíveis as da empresa ativa e as do próprio usuário.
-- Escrita só dentro da empresa ativa (quem pode convidar/alterar papéis é regra
-- da API, verificada na Etapa 1.3).
create policy membership_select on sdr.memberships for select to sdr_api
  using (org_id = sdr.current_org_id() or user_id = sdr.current_user_id());
create policy membership_write on sdr.memberships for insert to sdr_api
  with check (org_id = sdr.current_org_id());
create policy membership_update on sdr.memberships for update to sdr_api
  using (org_id = sdr.current_org_id())
  with check (org_id = sdr.current_org_id());
create policy membership_delete on sdr.memberships for delete to sdr_api
  using (org_id = sdr.current_org_id());

-- Perfis: o próprio usuário e os colegas da empresa ativa. Só edita o próprio.
create policy profile_select on sdr.profiles for select to sdr_api
  using (
    id = sdr.current_user_id()
    or exists (select 1 from sdr.memberships m
               where m.org_id = sdr.current_org_id() and m.user_id = profiles.id)
  );
create policy profile_update on sdr.profiles for update to sdr_api
  using (id = sdr.current_user_id())
  with check (id = sdr.current_user_id());

-- Planos: catálogo público para leitura.
create policy plans_read on sdr.plans for select to sdr_api using (true);

-- Lista de bloqueio: a empresa lê o bloqueio global e o seu; grava só o seu.
create policy suppression_select on sdr.suppression_list for select to sdr_api
  using (org_id is null or org_id = sdr.current_org_id());
create policy suppression_insert on sdr.suppression_list for insert to sdr_api
  with check (org_id = sdr.current_org_id());
create policy suppression_delete on sdr.suppression_list for delete to sdr_api
  using (org_id = sdr.current_org_id());

-- -----------------------------------------------------------------------------
-- Permissões de tabela para o papel da API
-- -----------------------------------------------------------------------------
grant select, insert, update, delete on all tables in schema sdr to sdr_api;
grant usage, select on all sequences in schema sdr to sdr_api;

-- Somente leitura.
revoke insert, update, delete on sdr.plans from sdr_api;
-- Somente inserção (trilhas imutáveis).
revoke update, delete on sdr.audit_logs, sdr.usage_ledger from sdr_api;
-- Empresas e perfis nascem por funções/gatilhos, nunca por insert direto.
revoke insert, delete on sdr.organizations, sdr.profiles from sdr_api;
-- Bloqueios não são editados: remove-se e cria-se outro.
revoke update on sdr.suppression_list from sdr_api;

-- As chaves públicas do Supabase não enxergam nada deste schema.
revoke all on all tables in schema sdr from anon, authenticated;
revoke all on all sequences in schema sdr from anon, authenticated;
revoke all on all functions in schema sdr from public, anon, authenticated;
grant execute on function sdr.current_org_id(), sdr.current_user_id(),
  sdr.create_organization(text, text) to sdr_api;
