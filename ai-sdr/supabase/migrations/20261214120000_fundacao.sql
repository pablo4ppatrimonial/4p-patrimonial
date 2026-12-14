-- =============================================================================
-- AI SDR · Migration 1/5 · Fundação: schema, papel da API, multiempresa,
-- planos, consumo, segredos e auditoria.
--
-- Modelo de isolamento (ver docs/database.md):
--   * Todas as tabelas ficam no schema `sdr`, que NÃO é exposto pela API REST
--     automática do Supabase (PostgREST) nem acessível às chaves anon/authenticated.
--   * A API conecta com o papel `sdr_api` (sem BYPASSRLS). No início de cada
--     transação ela define `app.org_id` (empresa ativa) e `app.user_id` (usuário
--     autenticado). As políticas RLS só liberam linhas da empresa ativa.
--   * Sem `app.org_id` definido, nenhuma linha de empresa é visível (falha fechada).
-- =============================================================================

create extension if not exists citext with schema extensions;
create extension if not exists pgcrypto with schema extensions;

create schema if not exists sdr;
revoke all on schema sdr from public;

-- Papel usado pela API e pelos workers. A senha é definida fora das migrations
-- (cofre de segredos em produção; supabase/seed.sql no ambiente local).
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'sdr_api') then
    create role sdr_api login nobypassrls noinherit;
  end if;
end
$$;
alter role sdr_api nobypassrls;
grant usage on schema sdr to sdr_api;
grant usage on schema extensions to sdr_api;

-- -----------------------------------------------------------------------------
-- Contexto da requisição
-- -----------------------------------------------------------------------------
create function sdr.current_org_id() returns uuid
  language sql stable
  set search_path = ''
as $$ select nullif(current_setting('app.org_id', true), '')::uuid $$;

create function sdr.current_user_id() returns uuid
  language sql stable
  set search_path = ''
as $$ select nullif(current_setting('app.user_id', true), '')::uuid $$;

comment on function sdr.current_org_id() is
  'Empresa ativa da transação (set_config(''app.org_id'', ..., true)). NULL = nenhuma.';
comment on function sdr.current_user_id() is
  'Usuário autenticado da transação (set_config(''app.user_id'', ..., true)). NULL = processo do sistema.';

create function sdr.touch_updated_at() returns trigger
  language plpgsql
  set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end
$$;

-- -----------------------------------------------------------------------------
-- Empresas, perfis e associação
-- -----------------------------------------------------------------------------
create table sdr.organizations (
  id         uuid primary key default gen_random_uuid(),
  name       text not null check (length(trim(name)) between 2 and 120),
  slug       extensions.citext not null unique
             check (slug ~ '^[a-z0-9]([a-z0-9-]{1,48}[a-z0-9])?$'),
  cnpj       text check (cnpj ~ '^[0-9]{14}$'),
  timezone   text not null default 'America/Sao_Paulo',
  status     text not null default 'active' check (status in ('active', 'suspended', 'canceled')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create trigger organizations_touch before update on sdr.organizations
  for each row execute function sdr.touch_updated_at();

-- Espelho de auth.users com dados de exibição. Criado automaticamente no cadastro.
create table sdr.profiles (
  id         uuid primary key references auth.users (id) on delete cascade,
  full_name  text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create trigger profiles_touch before update on sdr.profiles
  for each row execute function sdr.touch_updated_at();

create function sdr.handle_new_auth_user() returns trigger
  language plpgsql security definer
  set search_path = ''
as $$
begin
  insert into sdr.profiles (id, full_name)
  values (new.id, nullif(new.raw_user_meta_data ->> 'full_name', ''))
  on conflict (id) do nothing;
  return new;
end
$$;
create trigger on_auth_user_created_sdr after insert on auth.users
  for each row execute function sdr.handle_new_auth_user();

create table sdr.memberships (
  org_id     uuid not null references sdr.organizations (id) on delete cascade,
  user_id    uuid not null references sdr.profiles (id) on delete cascade,
  role       text not null check (role in ('owner', 'admin', 'manager', 'seller', 'viewer')),
  created_at timestamptz not null default now(),
  primary key (org_id, user_id)
);
create index memberships_user_idx on sdr.memberships (user_id);

-- Criação de empresa: único caminho para inserir em organizations. Roda com os
-- privilégios do dono da função porque, antes de a empresa existir, não há
-- `app.org_id` que o RLS possa aceitar. O usuário vira 'owner'.
create function sdr.create_organization(p_name text, p_slug text) returns uuid
  language plpgsql security definer
  set search_path = ''
as $$
declare
  v_user uuid := sdr.current_user_id();
  v_org  uuid;
begin
  if v_user is null then
    raise exception 'app.user_id não definido: só um usuário autenticado cria empresas'
      using errcode = '42501';
  end if;
  insert into sdr.organizations (name, slug) values (trim(p_name), lower(p_slug))
    returning id into v_org;
  insert into sdr.memberships (org_id, user_id, role) values (v_org, v_user, 'owner');
  return v_org;
end
$$;
revoke all on function sdr.create_organization(text, text) from public;
grant execute on function sdr.create_organization(text, text) to sdr_api;

-- -----------------------------------------------------------------------------
-- Planos, assinaturas e consumo
-- -----------------------------------------------------------------------------
create table sdr.plans (
  id                   uuid primary key default gen_random_uuid(),
  code                 text not null unique,
  name                 text not null,
  monthly_price_cents  int not null check (monthly_price_cents >= 0),
  included_minutes     int not null check (included_minutes >= 0),
  max_agents           int not null check (max_agents > 0),
  max_concurrent_calls int not null check (max_concurrent_calls > 0),
  features             jsonb not null default '{}',
  is_active            boolean not null default true,
  created_at           timestamptz not null default now()
);

create table sdr.subscriptions (
  id                   uuid primary key default gen_random_uuid(),
  org_id               uuid not null references sdr.organizations (id) on delete cascade,
  plan_id              uuid not null references sdr.plans (id),
  status               text not null check (status in ('trialing', 'active', 'past_due', 'canceled')),
  current_period_start timestamptz not null,
  current_period_end   timestamptz not null check (current_period_end > current_period_start),
  billing_provider     text,
  billing_ref          text,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);
create index subscriptions_org_idx on sdr.subscriptions (org_id);
create trigger subscriptions_touch before update on sdr.subscriptions
  for each row execute function sdr.touch_updated_at();

-- Livro-razão de consumo: só inserção. Correções são novas linhas 'adjustment'.
create table sdr.usage_ledger (
  id          bigint generated always as identity primary key,
  org_id      uuid not null references sdr.organizations (id) on delete cascade,
  kind        text not null check (kind in ('call_seconds', 'ai_analysis', 'phone_number',
                                            'credit_purchase', 'adjustment')),
  quantity    numeric not null,
  unit        text not null,
  cost_cents  int,
  price_cents int,
  call_id     uuid,
  note        text,
  created_at  timestamptz not null default now()
);
create index usage_ledger_org_idx on sdr.usage_ledger (org_id, created_at desc);

-- -----------------------------------------------------------------------------
-- Segredos de integrações (cifrados na aplicação: AES-GCM, chave fora do banco)
-- -----------------------------------------------------------------------------
create table sdr.secrets (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references sdr.organizations (id) on delete cascade,
  kind        text not null,
  ciphertext  bytea not null,
  key_version int not null,
  created_at  timestamptz not null default now(),
  rotated_at  timestamptz,
  unique (org_id, id)
);

-- -----------------------------------------------------------------------------
-- Auditoria: só inserção
-- -----------------------------------------------------------------------------
create table sdr.audit_logs (
  id            bigint generated always as identity primary key,
  org_id        uuid references sdr.organizations (id) on delete set null,
  actor_type    text not null check (actor_type in ('user', 'system', 'ai', 'integration')),
  actor_user_id uuid,
  action        text not null,
  entity_type   text,
  entity_id     text,
  diff          jsonb,
  ip            inet,
  request_id    text,
  created_at    timestamptz not null default now()
);
create index audit_logs_org_idx on sdr.audit_logs (org_id, created_at desc);
