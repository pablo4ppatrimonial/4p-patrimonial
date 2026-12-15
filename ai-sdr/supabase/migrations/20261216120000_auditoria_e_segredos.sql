-- =============================================================================
-- AI SDR · Migration 7 · Etapa 1.5: trilha de auditoria e segredos cifrados.
--
--   * Auditoria por gatilho: toda mudança nas tabelas sensíveis gera uma linha
--     em sdr.audit_logs, venha da API, de uma função do banco ou de um worker.
--     Não depende de a aplicação "lembrar" de registrar.
--     Quem fez, de onde e em qual requisição vêm do contexto da transação:
--     app.user_id, app.client_ip e app.request_id (definidos pela API).
--   * Colunas sensíveis (texto cifrado, hash de token) nunca entram no diff.
--   * sdr.secrets só aceita o formato de envelope gerado pela API (AES-256-GCM):
--     gravar um segredo em texto puro falha no próprio banco.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Segredos: formato do envelope
-- -----------------------------------------------------------------------------
-- Layout (ver services/api/sdr_api/core/crypto.py):
--   1 byte de versão do formato (0x01)
--   12 bytes nonce da chave mestra + 48 bytes chave de dados cifrada (32 + tag 16)
--   12 bytes nonce dos dados + texto cifrado + tag de 16 bytes
-- Cabeçalho + tags: 1 + 12 + 48 + 12 + 16 = 89 bytes; com pelo menos 1 byte de conteúdo, 90.
alter table sdr.secrets
  add constraint secrets_envelope_format
    check (octet_length(ciphertext) >= 90 and get_byte(ciphertext, 0) = 1),
  add constraint secrets_key_version_positive check (key_version >= 1),
  add constraint secrets_kind_format check (kind ~ '^[a-z0-9][a-z0-9_.:-]{0,63}$');

create index secrets_key_version_idx on sdr.secrets (key_version);

-- Rotação da chave mestra: o processo de rotação (papel sdr_api, sem empresa
-- ativa) precisa saber quais empresas têm segredos numa versão antiga. Devolve
-- só ids de empresa; o conteúdo continua protegido pelo RLS de cada uma.
create function sdr.orgs_with_secrets_below(p_key_version int) returns setof uuid
  language sql stable security definer
  set search_path = ''
as $$
  select distinct s.org_id from sdr.secrets s where s.key_version < p_key_version
$$;
revoke all on function sdr.orgs_with_secrets_below(int) from public, anon, authenticated;
grant execute on function sdr.orgs_with_secrets_below(int) to sdr_api;

-- -----------------------------------------------------------------------------
-- Auditoria
-- -----------------------------------------------------------------------------
-- Gatilho genérico. TG_ARGV: colunas que nunca entram no diff.
-- SECURITY DEFINER: grava mesmo quando a mudança vem de uma função do banco
-- sem empresa ativa (ex.: aceite de convite, criação de empresa). O papel
-- sdr_api continua sem UPDATE/DELETE em audit_logs.
create function sdr.audit_row_change() returns trigger
  language plpgsql security definer
  set search_path = ''
as $$
declare
  v_old     jsonb := case when tg_op in ('UPDATE', 'DELETE') then to_jsonb(old) end;
  v_new     jsonb := case when tg_op in ('INSERT', 'UPDATE') then to_jsonb(new) end;
  v_row     jsonb := coalesce(v_new, v_old);
  v_hidden  text[] := coalesce(tg_argv::text[], '{}') || array['updated_at'];
  v_org     uuid;
  v_user    uuid := nullif(current_setting('app.user_id', true), '')::uuid;
  v_ip      inet;
  v_diff    jsonb;
  v_col     text;
begin
  if tg_table_name = 'organizations' then
    v_org := (v_row ->> 'id')::uuid;
  else
    v_org := (v_row ->> 'org_id')::uuid;
    -- Remoção em cascata da própria empresa: a exclusão da empresa já foi
    -- registrada; não gera uma linha por filho (e a empresa não existe mais).
    if tg_op = 'DELETE' and v_org is not null
       and not exists (select 1 from sdr.organizations o where o.id = v_org) then
      return null;
    end if;
  end if;

  if tg_op = 'UPDATE' then
    v_diff := '{}';
    for v_col in select jsonb_object_keys(v_new) loop
      if v_col <> all (v_hidden) and v_new -> v_col is distinct from v_old -> v_col then
        v_diff := v_diff || jsonb_build_object(
          v_col, jsonb_build_object('de', v_old -> v_col, 'para', v_new -> v_col));
      end if;
    end loop;
    -- Mudou só o que está oculto (ex.: updated_at): registra que houve mudança
    -- em campo protegido, sem o valor.
    if v_diff = '{}' then
      if v_new - 'updated_at' = v_old - 'updated_at' then
        return null;  -- nada mudou de fato
      end if;
      v_diff := jsonb_build_object('campos_protegidos', 'alterados');
    end if;
    v_diff := jsonb_build_object('alteracoes', v_diff);
  elsif tg_op = 'INSERT' then
    v_diff := jsonb_build_object('novo', v_new - v_hidden);
  else
    v_diff := jsonb_build_object('anterior', v_old - v_hidden);
  end if;

  begin
    v_ip := nullif(current_setting('app.client_ip', true), '')::inet;
  exception when invalid_text_representation then
    v_ip := null;
  end;

  insert into sdr.audit_logs
    (org_id, actor_type, actor_user_id, action, entity_type, entity_id, diff, ip, request_id)
  values (
    case when tg_op = 'DELETE' and tg_table_name = 'organizations' then null else v_org end,
    case when v_user is null then 'system' else 'user' end,
    v_user,
    tg_table_name || '.' || lower(tg_op),
    tg_table_name,
    coalesce(v_row ->> 'id', v_row ->> 'user_id'),
    case when tg_op = 'DELETE' and tg_table_name = 'organizations'
         then v_diff || jsonb_build_object('empresa', v_org) else v_diff end,
    v_ip,
    nullif(current_setting('app.request_id', true), '')
  );
  return null;
end
$$;
revoke all on function sdr.audit_row_change() from public, anon, authenticated;

-- Tabelas auditadas. Segundo item: colunas ocultas no diff.
do $$
declare
  r record;
begin
  for r in
    select * from (values
      ('organizations',      array[]::text[]),
      ('memberships',        array[]::text[]),
      ('invitations',        array['token_hash']),
      ('subscriptions',      array[]::text[]),
      ('secrets',            array['ciphertext']),
      ('integrations',       array[]::text[]),
      ('telephony_accounts', array[]::text[]),
      ('phone_numbers',      array[]::text[]),
      ('outbound_webhooks',  array[]::text[]),
      ('calling_policies',   array[]::text[]),
      ('suppression_list',   array[]::text[]),
      ('lead_consents',      array['evidence'])
    ) as t(tbl, hidden)
  loop
    execute format(
      'create trigger %I after insert or update or delete on sdr.%I
         for each row execute function sdr.audit_row_change(%s)',
      r.tbl || '_audit', r.tbl,
      coalesce((select string_agg(quote_literal(c), ', ') from unnest(r.hidden) c), ''));
  end loop;
end
$$;

-- Leitura da trilha pela API: só a empresa ativa (RLS) e só owner/admin
-- (conferido na API). Ninguém altera nem apaga.
create index audit_logs_org_id_idx on sdr.audit_logs (org_id, id desc);
