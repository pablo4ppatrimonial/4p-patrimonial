-- =============================================================================
-- AI SDR · Migration 2/5 · Telefonia, roteiros SPIN, regras de qualificação,
-- políticas de ligação e agentes.
--
-- Chaves estrangeiras entre tabelas de empresa usam (org_id, id): o banco
-- impede que um registro aponte para outro de outra empresa.
-- =============================================================================

create table sdr.telephony_accounts (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references sdr.organizations (id) on delete cascade,
  provider   text not null,                     -- twilio_sip, telnyx, operadora nacional...
  secret_id  uuid,
  sip_trunk  jsonb not null default '{}',       -- endereços e parâmetros; nunca senhas
  status     text not null default 'pending' check (status in ('pending', 'active', 'disabled')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, secret_id) references sdr.secrets (org_id, id) on delete set null (secret_id)
);
create trigger telephony_accounts_touch before update on sdr.telephony_accounts
  for each row execute function sdr.touch_updated_at();

create table sdr.phone_numbers (
  id                   uuid primary key default gen_random_uuid(),
  org_id               uuid not null references sdr.organizations (id) on delete cascade,
  telephony_account_id uuid not null,
  e164                 text not null unique check (e164 ~ '^\+[1-9][0-9]{7,14}$'),
  is_0303              boolean not null default false,
  verified_origin      boolean not null default false,   -- Origem Verificada (STIR/SHAKEN)
  max_concurrent_calls int not null default 2 check (max_concurrent_calls between 1 and 100),
  status               text not null default 'active' check (status in ('active', 'disabled')),
  created_at           timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, telephony_account_id) references sdr.telephony_accounts (org_id, id)
);

create table sdr.spin_scripts (
  id                 uuid primary key default gen_random_uuid(),
  org_id             uuid not null references sdr.organizations (id) on delete cascade,
  name               text not null,
  version            int not null default 1 check (version > 0),
  company_context    text not null,
  icp                text,
  -- {situation:{objectives:[], questions:[]}, problem:{...}, implication:{...}, need_payoff:{...}}
  stages             jsonb not null check (stages ?& array['situation', 'problem', 'implication', 'need_payoff']),
  objection_handlers jsonb not null default '[]',
  forbidden_topics   jsonb not null default '[]',
  is_published       boolean not null default false,
  created_by         uuid references sdr.profiles (id) on delete set null,
  created_at         timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, name, version)
);

create table sdr.qualification_configs (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references sdr.organizations (id) on delete cascade,
  name           text not null,
  -- pesos por critério: interest, urgency, need, budget, icp_fit, availability, objections
  weights        jsonb not null,
  hot_threshold  smallint not null default 80,
  warm_threshold smallint not null default 50,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (org_id, id),
  check (0 < warm_threshold and warm_threshold < hot_threshold and hot_threshold <= 100)
);
create trigger qualification_configs_touch before update on sdr.qualification_configs
  for each row execute function sdr.touch_updated_at();

create table sdr.calling_policies (
  id                       uuid primary key default gen_random_uuid(),
  org_id                   uuid not null references sdr.organizations (id) on delete cascade,
  name                     text not null,
  -- {"mon":[["09:00","20:00"]], ...} no fuso do lead
  windows                  jsonb not null,
  skip_holidays            boolean not null default true,
  max_attempts             smallint not null default 4 check (max_attempts between 1 and 10),
  min_interval_minutes     int not null default 120 check (min_interval_minutes >= 30),
  max_attempts_per_day     smallint not null default 2 check (max_attempts_per_day between 1 and 5),
  record_calls             boolean not null default false,
  recording_retention_days int not null default 90 check (recording_retention_days between 1 and 1825),
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now(),
  unique (org_id, id)
);
create trigger calling_policies_touch before update on sdr.calling_policies
  for each row execute function sdr.touch_updated_at();

create table sdr.agents (
  id                      uuid primary key default gen_random_uuid(),
  org_id                  uuid not null references sdr.organizations (id) on delete cascade,
  name                    text not null,               -- nome que o agente fala
  persona                 text,
  voice_mode              text not null default 'cascade' check (voice_mode in ('cascade', 'realtime')),
  voice_settings          jsonb not null default '{}',
  llm_model               text not null,
  spin_script_id          uuid,
  qualification_config_id uuid,
  calling_policy_id       uuid,
  transfer_target         text,
  leave_voicemail         boolean not null default false,
  status                  text not null default 'draft' check (status in ('draft', 'active', 'paused')),
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, spin_script_id) references sdr.spin_scripts (org_id, id)
    on delete set null (spin_script_id),
  foreign key (org_id, qualification_config_id) references sdr.qualification_configs (org_id, id)
    on delete set null (qualification_config_id),
  foreign key (org_id, calling_policy_id) references sdr.calling_policies (org_id, id)
    on delete set null (calling_policy_id)
);
create trigger agents_touch before update on sdr.agents
  for each row execute function sdr.touch_updated_at();
