-- =============================================================================
-- AI SDR · Migration 3/5 · Campanhas, leads, consentimento, lista de bloqueio,
-- chamadas, transcrições, gravações, análises e revisões de qualidade.
-- =============================================================================

create table sdr.campaigns (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references sdr.organizations (id) on delete cascade,
  name         text not null,
  source       text not null check (source in ('meta_lead_ads', 'webhook', 'csv', 'manual', 'whatsapp')),
  external_ref text,
  agent_id     uuid,
  status       text not null default 'active' check (status in ('active', 'paused', 'archived')),
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, agent_id) references sdr.agents (org_id, id) on delete set null (agent_id)
);
create trigger campaigns_touch before update on sdr.campaigns
  for each row execute function sdr.touch_updated_at();

create table sdr.leads (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null references sdr.organizations (id) on delete cascade,
  campaign_id     uuid,
  full_name       text,
  phone_e164      text not null check (phone_e164 ~ '^\+[1-9][0-9]{7,14}$'),
  email           extensions.citext,
  source          text not null,
  source_ref      text,
  raw_payload     jsonb,
  status          text not null default 'new'
                  check (status in ('new', 'queued', 'calling', 'contacted', 'qualified', 'disqualified',
                                    'handed_off', 'scheduled', 'opted_out', 'unreachable')),
  score           smallint check (score between 0 and 100),
  temperature     text check (temperature in ('hot', 'warm', 'cold')),
  next_action     text,
  next_attempt_at timestamptz,
  attempts_count  smallint not null default 0 check (attempts_count >= 0),
  owner_user_id   uuid,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, source, source_ref),
  foreign key (org_id, campaign_id) references sdr.campaigns (org_id, id) on delete set null (campaign_id),
  -- O responsável precisa ser membro da mesma empresa.
  foreign key (org_id, owner_user_id) references sdr.memberships (org_id, user_id)
    on delete set null (owner_user_id)
);
create index leads_queue_idx on sdr.leads (org_id, status, next_attempt_at);
create index leads_phone_idx on sdr.leads (org_id, phone_e164);
create index leads_created_idx on sdr.leads (org_id, created_at desc);
create trigger leads_touch before update on sdr.leads
  for each row execute function sdr.touch_updated_at();

create table sdr.lead_consents (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references sdr.organizations (id) on delete cascade,
  lead_id      uuid not null,
  legal_basis  text not null check (legal_basis in ('consent', 'legitimate_interest', 'contract')),
  channel      text not null,
  notice_text  text,
  evidence     jsonb,
  collected_at timestamptz not null,
  revoked_at   timestamptz,
  created_at   timestamptz not null default now(),
  foreign key (org_id, lead_id) references sdr.leads (org_id, id) on delete cascade
);
create index lead_consents_lead_idx on sdr.lead_consents (org_id, lead_id);

-- org_id NULL = bloqueio global da plataforma (vale para todas as empresas;
-- só a equipe da plataforma grava esse tipo de linha).
create table sdr.suppression_list (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid references sdr.organizations (id) on delete cascade,
  phone_e164 text not null check (phone_e164 ~ '^\+[1-9][0-9]{7,14}$'),
  reason     text not null check (reason in ('opt_out', 'registry', 'manual', 'invalid', 'complaint')),
  source     text,
  created_at timestamptz not null default now(),
  unique nulls not distinct (org_id, phone_e164)
);
create index suppression_phone_idx on sdr.suppression_list (phone_e164);

create table sdr.calls (
  id                uuid primary key default gen_random_uuid(),
  org_id            uuid not null references sdr.organizations (id) on delete cascade,
  lead_id           uuid not null,
  agent_id          uuid,
  campaign_id       uuid,
  phone_number_id   uuid,
  direction         text not null check (direction in ('outbound', 'inbound')),
  attempt_number    smallint not null check (attempt_number > 0),
  provider          text not null,
  provider_call_id  text,
  status            text not null default 'queued'
                    check (status in ('queued', 'dialing', 'ringing', 'in_progress', 'completed',
                                      'no_answer', 'busy', 'failed', 'voicemail', 'canceled')),
  answered_by       text check (answered_by in ('human', 'machine', 'unknown')),
  end_reason        text,
  recording_enabled boolean not null default false,
  started_at        timestamptz,
  answered_at       timestamptz,
  ended_at          timestamptz,
  billable_seconds  int check (billable_seconds >= 0),
  cost_cents        int,
  latency_stats     jsonb,
  created_at        timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, lead_id) references sdr.leads (org_id, id) on delete cascade,
  foreign key (org_id, agent_id) references sdr.agents (org_id, id) on delete set null (agent_id),
  foreign key (org_id, campaign_id) references sdr.campaigns (org_id, id) on delete set null (campaign_id),
  foreign key (org_id, phone_number_id) references sdr.phone_numbers (org_id, id)
    on delete set null (phone_number_id)
);
create index calls_org_created_idx on sdr.calls (org_id, created_at desc);
create index calls_lead_idx on sdr.calls (org_id, lead_id);
create unique index calls_provider_idx on sdr.calls (provider, provider_call_id)
  where provider_call_id is not null;

create table sdr.call_events (
  id          bigint generated always as identity primary key,
  org_id      uuid not null,
  call_id     uuid not null,
  type        text not null,
  payload     jsonb not null default '{}',
  occurred_at timestamptz not null default now(),
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete cascade
);
create index call_events_call_idx on sdr.call_events (call_id, occurred_at);

create table sdr.transcript_segments (
  id         bigint generated always as identity primary key,
  org_id     uuid not null,
  call_id    uuid not null,
  speaker    text not null check (speaker in ('agent', 'lead', 'system')),
  text       text not null,
  start_ms   int not null check (start_ms >= 0),
  end_ms     int check (end_ms >= start_ms),
  confidence real check (confidence between 0 and 1),
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete cascade
);
create index transcript_segments_call_idx on sdr.transcript_segments (call_id, start_ms);

create table sdr.call_recordings (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null,
  call_id         uuid not null,
  storage_path    text not null,
  duration_s      int check (duration_s >= 0),
  retention_until date not null,
  deleted_at      timestamptz,
  created_at      timestamptz not null default now(),
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete cascade
);

create table sdr.call_analyses (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null,
  call_id         uuid not null unique,
  summary         text not null,
  spin            jsonb not null,
  objections      jsonb not null default '[]',
  buying_intent   text check (buying_intent in ('none', 'low', 'medium', 'high')),
  signals         jsonb not null,
  score           smallint not null check (score between 0 and 100),
  score_breakdown jsonb not null,
  temperature     text not null check (temperature in ('hot', 'warm', 'cold')),
  next_action     text not null,
  model           text not null,
  prompt_version  text not null,
  created_at      timestamptz not null default now(),
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete cascade
);

create table sdr.qa_reviews (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null,
  call_id          uuid not null,
  reviewer_type    text not null check (reviewer_type in ('ai', 'human')),
  reviewer_user_id uuid,
  rubric           jsonb not null,
  compliance_flags text[] not null default '{}',
  quality_score    smallint check (quality_score between 0 and 100),
  notes            text,
  created_at       timestamptz not null default now(),
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete cascade,
  foreign key (org_id, reviewer_user_id) references sdr.memberships (org_id, user_id)
    on delete set null (reviewer_user_id)
);
create index qa_reviews_call_idx on sdr.qa_reviews (org_id, call_id);
