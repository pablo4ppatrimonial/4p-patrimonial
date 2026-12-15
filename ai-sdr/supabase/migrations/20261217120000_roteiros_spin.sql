-- =============================================================================
-- AI SDR · Etapa 2.4 · Roteiros SPIN versionados.
--
-- * Cada roteiro tem versões (org, name, version). Só uma versão por nome fica
--   publicada; é a que os agentes usam.
-- * Versão publicada é imutável: para mudar, cria-se uma nova versão. O banco
--   garante isso (gatilho), não só a API. Só é permitido despublicar.
-- * Toda mudança vai para a trilha de auditoria.
-- =============================================================================

alter table sdr.spin_scripts
  add column updated_at timestamptz not null default now();

create trigger spin_scripts_touch before update on sdr.spin_scripts
  for each row execute function sdr.touch_updated_at();

create unique index spin_scripts_one_published
  on sdr.spin_scripts (org_id, name) where is_published;

create function sdr.spin_scripts_freeze_published() returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if old.is_published and (
       new.name               is distinct from old.name
    or new.version            is distinct from old.version
    or new.company_context    is distinct from old.company_context
    or new.icp                is distinct from old.icp
    or new.stages             is distinct from old.stages
    or new.objection_handlers is distinct from old.objection_handlers
    or new.forbidden_topics   is distinct from old.forbidden_topics
    or new.org_id             is distinct from old.org_id
  ) then
    raise exception 'versão publicada de roteiro não pode ser alterada; crie uma nova versão'
      using errcode = 'P0001', hint = 'spin_script_published';
  end if;
  return new;
end
$$;

create trigger spin_scripts_freeze before update on sdr.spin_scripts
  for each row execute function sdr.spin_scripts_freeze_published();

create function sdr.spin_scripts_no_delete_published() returns trigger
language plpgsql
set search_path = ''
as $$
begin
  -- Exclusão em cascata da empresa: deixa passar.
  if old.is_published and exists (select 1 from sdr.organizations where id = old.org_id) then
    raise exception 'versão publicada de roteiro não pode ser excluída'
      using errcode = 'P0001', hint = 'spin_script_published';
  end if;
  return old;
end
$$;

create trigger spin_scripts_no_delete before delete on sdr.spin_scripts
  for each row execute function sdr.spin_scripts_no_delete_published();

revoke all on function sdr.spin_scripts_freeze_published() from public, anon, authenticated;
revoke all on function sdr.spin_scripts_no_delete_published() from public, anon, authenticated;

create trigger spin_scripts_audit after insert or update or delete on sdr.spin_scripts
  for each row execute function sdr.audit_row_change();
