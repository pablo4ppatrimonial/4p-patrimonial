-- Cenário: roteiros SPIN versionados. Versão publicada é imutável e única por
-- nome; mudanças vão para a auditoria. Tudo como o papel da API (sdr_api).
begin;
select plan(11);

insert into auth.users (id, email, email_confirmed_at) values
  ('a1000000-0000-4000-8000-00000000000a', 'dona-roteiro@teste.local', now());

grant sdr_api to postgres;
set local role sdr_api;
select set_config('app.user_id', 'a1000000-0000-4000-8000-00000000000a', true);
select set_config('t.org', sdr.create_organization('Empresa Roteiro', 'empresa-roteiro')::text, true);
select sdr.enter_org(current_setting('t.org')::uuid);

select set_config('t.stages',
  '{"situation":{"objectives":["a"]},"problem":{"objectives":["b"]},'
  '"implication":{"objectives":["c"]},"need_payoff":{"objectives":["d"]}}', true);

insert into sdr.spin_scripts (id, org_id, name, version, company_context, stages) values
  ('5c000000-0000-4000-8000-000000000001', current_setting('t.org')::uuid, 'Padrão', 1,
   'contexto', current_setting('t.stages')::jsonb),
  ('5c000000-0000-4000-8000-000000000002', current_setting('t.org')::uuid, 'Padrão', 2,
   'contexto v2', current_setting('t.stages')::jsonb);

-- Rascunho pode ser editado.
update sdr.spin_scripts set company_context = 'contexto editado'
 where id = '5c000000-0000-4000-8000-000000000001';
select is(
  (select company_context from sdr.spin_scripts where id = '5c000000-0000-4000-8000-000000000001'),
  'contexto editado', 'rascunho pode ser editado');

update sdr.spin_scripts set is_published = true where id = '5c000000-0000-4000-8000-000000000001';

select throws_ok(
  $$update sdr.spin_scripts set company_context = 'mudou'
     where id = '5c000000-0000-4000-8000-000000000001'$$,
  'P0001', 'versão publicada de roteiro não pode ser alterada; crie uma nova versão',
  'versão publicada não pode ser alterada');
select throws_ok(
  $$update sdr.spin_scripts set stages = stages || '{"situation":{"objectives":["x"]}}'
     where id = '5c000000-0000-4000-8000-000000000001'$$,
  'P0001', null, 'etapas da versão publicada não mudam');
select throws_ok(
  $$update sdr.spin_scripts set is_published = true
     where id = '5c000000-0000-4000-8000-000000000002'$$,
  '23505', null, 'só uma versão publicada por nome');
select throws_ok(
  $$delete from sdr.spin_scripts where id = '5c000000-0000-4000-8000-000000000001'$$,
  'P0001', 'versão publicada de roteiro não pode ser excluída',
  'versão publicada não pode ser excluída');

-- Trocar a versão publicada: despublica a atual e publica a nova.
update sdr.spin_scripts set is_published = false where id = '5c000000-0000-4000-8000-000000000001';
update sdr.spin_scripts set is_published = true where id = '5c000000-0000-4000-8000-000000000002';
select results_eq(
  $$select version from sdr.spin_scripts where is_published order by version$$,
  $$values (2)$$, 'despublicar e publicar outra versão funciona');

select throws_ok(
  $$insert into sdr.spin_scripts (org_id, name, version, company_context, stages)
    values (current_setting('t.org')::uuid, 'Padrão', 2, 'x', current_setting('t.stages')::jsonb)$$,
  '23505', null, 'nome e versão não se repetem');
select throws_ok(
  $$insert into sdr.spin_scripts (org_id, name, company_context, stages)
    values (current_setting('t.org')::uuid, 'Sem etapas', 'x', '{"situation":{}}')$$,
  '23514', null, 'roteiro sem as quatro etapas é recusado');

-- Rascunho pode ser excluído.
delete from sdr.spin_scripts where id = '5c000000-0000-4000-8000-000000000001';
select is((select count(*)::int from sdr.spin_scripts), 1, 'versão não publicada pode ser excluída');

-- Auditoria
select is(
  (select count(*)::int from sdr.audit_logs where action like 'spin_scripts.%'), 7,
  'criação, edições, publicações e exclusão de roteiro vão para a auditoria');
select ok(
  exists (select 1 from sdr.audit_logs where action = 'spin_scripts.update'
           and diff -> 'alteracoes' -> 'is_published' = '{"de": false, "para": true}'),
  'publicação aparece com o campo alterado');

select * from finish();
rollback;
