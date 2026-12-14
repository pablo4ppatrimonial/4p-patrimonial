-- =============================================================================
-- AI SDR · Migration 4/5 · Encaminhamento, reuniões, follow-up, integrações e
-- webhooks de saída.
-- =============================================================================

create table sdr.handoffs (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null,
  lead_id    uuid not null,
  call_id    uuid,
  to_user_id uuid,
  channel    text not null check (channel in ('live_transfer', 'notification', 'crm')),
  status     text not null default 'pending' check (status in ('pending', 'delivered', 'accepted', 'failed')),
  created_at timestamptz not null default now(),
  foreign key (org_id, lead_id) references sdr.leads (org_id, id) on delete cascade,
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete set null (call_id),
  foreign key (org_id, to_user_id) references sdr.memberships (org_id, user_id) on delete set null (to_user_id)
);
create index handoffs_lead_idx on sdr.handoffs (org_id, lead_id);

create table sdr.meetings (
  id                uuid primary key default gen_random_uuid(),
  org_id            uuid not null,
  lead_id           uuid not null,
  call_id           uuid,
  owner_user_id     uuid,
  starts_at         timestamptz not null,
  ends_at           timestamptz not null check (ends_at > starts_at),
  calendar_provider text,
  external_event_id text,
  status            text not null default 'scheduled'
                    check (status in ('scheduled', 'rescheduled', 'canceled', 'done', 'no_show')),
  created_at        timestamptz not null default now(),
  foreign key (org_id, lead_id) references sdr.leads (org_id, id) on delete cascade,
  foreign key (org_id, call_id) references sdr.calls (org_id, id) on delete set null (call_id),
  foreign key (org_id, owner_user_id) references sdr.memberships (org_id, user_id)
    on delete set null (owner_user_id)
);
create index meetings_org_starts_idx on sdr.meetings (org_id, starts_at);

create table sdr.follow_up_tasks (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null,
  lead_id    uuid not null,
  kind       text not null check (kind in ('call', 'whatsapp', 'email', 'human_task')),
  due_at     timestamptz not null,
  status     text not null default 'pending' check (status in ('pending', 'done', 'canceled', 'failed')),
  reason     text,
  created_by text not null check (created_by in ('system', 'ai', 'user')),
  created_at timestamptz not null default now(),
  foreign key (org_id, lead_id) references sdr.leads (org_id, id) on delete cascade
);
create index follow_up_due_idx on sdr.follow_up_tasks (org_id, status, due_at);

create table sdr.integrations (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references sdr.organizations (id) on delete cascade,
  kind       text not null check (kind in ('meta_lead_ads', 'inbound_webhook', 'whatsapp_cloud',
                                           'google_calendar', 'crm')),
  config     jsonb not null default '{}',
  secret_id  uuid,
  status     text not null default 'pending' check (status in ('pending', 'active', 'error', 'disabled')),
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (org_id, secret_id) references sdr.secrets (org_id, id) on delete set null (secret_id)
);
create trigger integrations_touch before update on sdr.integrations
  for each row execute function sdr.touch_updated_at();

create table sdr.outbound_webhooks (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references sdr.organizations (id) on delete cascade,
  url        text not null check (url ~ '^https://'),
  events     text[] not null check (cardinality(events) > 0),
  secret_id  uuid,
  active     boolean not null default true,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, secret_id) references sdr.secrets (org_id, id) on delete set null (secret_id)
);

create table sdr.webhook_deliveries (
  id            bigint generated always as identity primary key,
  org_id        uuid not null,
  webhook_id    uuid not null,
  event         text not null,
  payload       jsonb not null,
  status        text not null default 'pending' check (status in ('pending', 'delivered', 'failed')),
  attempts      smallint not null default 0,
  last_error    text,
  next_retry_at timestamptz,
  created_at    timestamptz not null default now(),
  foreign key (org_id, webhook_id) references sdr.outbound_webhooks (org_id, id) on delete cascade
);
create index webhook_deliveries_pending_idx on sdr.webhook_deliveries (status, next_retry_at)
  where status = 'pending';
