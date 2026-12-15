-- =============================================================================
-- AI SDR · Migration 6 · Etapa 1.3: entrada na empresa, convites e papéis.
--
--   * sdr.enter_org(): único jeito de a API ativar uma empresa para um usuário.
--     Confere a associação ANTES de definir app.org_id, na mesma transação.
--   * sdr.invitations: convites por e-mail com token (só o hash fica no banco).
--   * sdr.accept_invitation(): o convidado entra na empresa. Exige e-mail
--     confirmado e igual ao do convite.
--   * Gatilho que impede a empresa de ficar sem nenhum 'owner'.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Entrada na empresa
-- -----------------------------------------------------------------------------
-- SECURITY INVOKER de propósito: a leitura de memberships passa pelo RLS
-- (membership_select libera as linhas do próprio usuário via app.user_id).
create function sdr.enter_org(p_org_id uuid) returns text
  language plpgsql
  set search_path = ''
as $$
declare
  v_user uuid := sdr.current_user_id();
  v_role text;
begin
  if v_user is null then
    raise exception 'app.user_id não definido' using errcode = '42501';
  end if;
  if sdr.current_org_id() is not null then
    raise exception 'empresa já ativada nesta transação' using errcode = '42501';
  end if;

  select m.role into v_role
    from sdr.memberships m
   where m.org_id = p_org_id and m.user_id = v_user;
  if v_role is null then
    -- Mesmo erro para "empresa não existe" e "não é membro": não revela quais existem.
    raise exception 'sem acesso a esta empresa' using errcode = '42501';
  end if;

  perform set_config('app.org_id', p_org_id::text, true);
  return v_role;
end
$$;
revoke all on function sdr.enter_org(uuid) from public;
grant execute on function sdr.enter_org(uuid) to sdr_api;

-- -----------------------------------------------------------------------------
-- Convites
-- -----------------------------------------------------------------------------
create table sdr.invitations (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references sdr.organizations (id) on delete cascade,
  email       extensions.citext not null check (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  -- 'owner' não é convidável: vira-se owner por promoção de outro owner.
  role        text not null check (role in ('admin', 'manager', 'seller', 'viewer')),
  token_hash  bytea not null unique check (length(token_hash) = 32),
  invited_by  uuid,
  expires_at  timestamptz not null,
  accepted_at timestamptz,
  accepted_by uuid references sdr.profiles (id) on delete set null,
  revoked_at  timestamptz,
  created_at  timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, invited_by) references sdr.memberships (org_id, user_id)
    on delete set null (invited_by),
  check (expires_at > created_at),
  check (accepted_at is null or revoked_at is null)
);
-- Um convite pendente por e-mail em cada empresa.
create unique index invitations_pending_email_uq on sdr.invitations (org_id, email)
  where accepted_at is null and revoked_at is null;

alter table sdr.invitations enable row level security;
alter table sdr.invitations force row level security;
create policy tenant_isolation on sdr.invitations for all to sdr_api
  using (org_id = sdr.current_org_id())
  with check (org_id = sdr.current_org_id());
grant select, insert, update on sdr.invitations to sdr_api;
revoke all on sdr.invitations from anon, authenticated, public;

-- Aceite: roda como dono da função porque o convidado ainda não é membro
-- (não há app.org_id que o RLS aceite). Confere tudo antes de inserir.
create function sdr.accept_invitation(p_token text) returns uuid
  language plpgsql security definer
  set search_path = ''
as $$
declare
  v_user  uuid := sdr.current_user_id();
  v_email extensions.citext;
  v_inv   sdr.invitations%rowtype;
begin
  if v_user is null then
    raise exception 'app.user_id não definido' using errcode = '42501';
  end if;
  if p_token is null or length(p_token) < 32 then
    raise exception 'convite inválido' using errcode = 'P0002';
  end if;

  select u.email into v_email
    from auth.users u
   where u.id = v_user and u.email_confirmed_at is not null;
  if v_email is null then
    raise exception 'confirme seu e-mail antes de aceitar o convite' using errcode = '42501';
  end if;

  select * into v_inv
    from sdr.invitations i
   where i.token_hash = extensions.digest(p_token, 'sha256')
     for update;
  if not found or v_inv.revoked_at is not null or v_inv.accepted_at is not null
     or v_inv.expires_at <= now() then
    raise exception 'convite inválido ou expirado' using errcode = 'P0002';
  end if;
  if v_inv.email <> v_email then
    raise exception 'este convite é para outro e-mail' using errcode = '42501';
  end if;

  insert into sdr.memberships (org_id, user_id, role)
  values (v_inv.org_id, v_user, v_inv.role)
  on conflict (org_id, user_id) do nothing;  -- já membro: mantém o papel atual

  update sdr.invitations
     set accepted_at = now(), accepted_by = v_user
   where id = v_inv.id;

  return v_inv.org_id;
end
$$;
revoke all on function sdr.accept_invitation(text) from public;
grant execute on function sdr.accept_invitation(text) to sdr_api;

-- -----------------------------------------------------------------------------
-- A empresa nunca fica sem owner
-- -----------------------------------------------------------------------------
-- SECURITY DEFINER para enxergar todos os owners, independente do RLS.
-- Quando a própria empresa está sendo apagada (cascata), não bloqueia.
create function sdr.ensure_org_keeps_owner() returns trigger
  language plpgsql security definer
  set search_path = ''
as $$
begin
  if old.role <> 'owner' then
    return null;
  end if;
  if tg_op = 'UPDATE' and new.role = 'owner' and new.org_id = old.org_id then
    return null;
  end if;
  if not exists (select 1 from sdr.organizations o where o.id = old.org_id) then
    return null;
  end if;
  if not exists (select 1 from sdr.memberships m
                  where m.org_id = old.org_id and m.role = 'owner') then
    raise exception 'a empresa precisa de pelo menos um owner' using errcode = '23514';
  end if;
  return null;
end
$$;
create constraint trigger memberships_keep_owner
  after update or delete on sdr.memberships
  deferrable initially immediate
  for each row execute function sdr.ensure_org_keeps_owner();

-- -----------------------------------------------------------------------------
-- E-mail no perfil (para a lista de membros), sincronizado com o Auth
-- -----------------------------------------------------------------------------
alter table sdr.profiles add column email extensions.citext;
update sdr.profiles p set email = u.email from auth.users u where u.id = p.id;

create or replace function sdr.handle_new_auth_user() returns trigger
  language plpgsql security definer
  set search_path = ''
as $$
begin
  insert into sdr.profiles (id, full_name, email)
  values (new.id, nullif(new.raw_user_meta_data ->> 'full_name', ''), new.email)
  on conflict (id) do nothing;
  return new;
end
$$;

create function sdr.handle_auth_user_email_change() returns trigger
  language plpgsql security definer
  set search_path = ''
as $$
begin
  update sdr.profiles set email = new.email where id = new.id;
  return null;
end
$$;
create trigger on_auth_user_email_changed_sdr after update of email on auth.users
  for each row when (old.email is distinct from new.email)
  execute function sdr.handle_auth_user_email_change();

-- O e-mail vem do Auth: a API não altera.
revoke update on sdr.profiles from sdr_api;
grant update (full_name) on sdr.profiles to sdr_api;
