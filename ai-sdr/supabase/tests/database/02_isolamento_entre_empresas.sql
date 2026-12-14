-- Cenário: duas empresas reais criadas pelo caminho oficial (create_organization),
-- cada uma com um lead. Tudo executado como o papel da API (sdr_api), tentando
-- ler, alterar e referenciar dados da outra empresa.
begin;
select plan(25);

-- ---------- Preparação ----------
insert into auth.users (id, email, raw_user_meta_data) values
  ('a0000000-0000-4000-8000-00000000000a', 'usuario.a@teste.local', '{"full_name":"Usuária A"}'),
  ('b0000000-0000-4000-8000-00000000000b', 'usuario.b@teste.local', '{}');

select is((select full_name from sdr.profiles where id = 'a0000000-0000-4000-8000-00000000000a'),
  'Usuária A', 'cadastro no Auth cria o perfil automaticamente');

insert into sdr.suppression_list (org_id, phone_e164, reason, source)
  values (null, '+5511900000000', 'registry', 'bloqueio global de teste');

grant sdr_api to postgres;   -- só dentro desta transação (rollback no fim)
set local role sdr_api;

-- Empresa A
select set_config('app.user_id', 'a0000000-0000-4000-8000-00000000000a', true);
select set_config('t.org_a', sdr.create_organization('Empresa A', 'empresa-a')::text, true);
select set_config('app.org_id', current_setting('t.org_a'), true);
insert into sdr.leads (org_id, phone_e164, source, full_name)
  values (current_setting('t.org_a')::uuid, '+5511987654321', 'manual', 'Lead da A');

-- Empresa B
select set_config('app.user_id', 'b0000000-0000-4000-8000-00000000000b', true);
select set_config('t.org_b', sdr.create_organization('Empresa B', 'empresa-b')::text, true);
select set_config('app.org_id', current_setting('t.org_b'), true);
with l as (insert into sdr.leads (org_id, phone_e164, source, full_name)
           values (current_setting('t.org_b')::uuid, '+5511912345678', 'manual', 'Lead da B')
           returning id)
select set_config('t.lead_b', id::text, true) from l;

-- ---------- A partir daqui: usuário A, empresa A ----------
select set_config('app.user_id', 'a0000000-0000-4000-8000-00000000000a', true);
select set_config('app.org_id', current_setting('t.org_a'), true);

select results_eq('select full_name from sdr.leads', $$values ('Lead da A'::text)$$,
  'empresa A só enxerga o próprio lead');

select is_empty(
  format('select 1 from sdr.leads where id = %L', current_setting('t.lead_b')),
  'lead da B é invisível mesmo buscando pelo id');

select throws_ok(
  format($$insert into sdr.leads (org_id, phone_e164, source)
           values (%L, '+5511955554444', 'manual')$$, current_setting('t.org_b')),
  '42501', null, 'não grava lead em nome de outra empresa');

select is_empty(
  format($$update sdr.leads set full_name = 'invadido' where id = %L returning id$$,
         current_setting('t.lead_b')),
  'não altera lead de outra empresa');

select is_empty(
  format('delete from sdr.leads where id = %L returning id', current_setting('t.lead_b')),
  'não apaga lead de outra empresa');

select throws_ok(
  format($$update sdr.leads set org_id = %L$$, current_setting('t.org_b')),
  '42501', null, 'não move o próprio lead para outra empresa');

select throws_ok(
  format($$insert into sdr.calls (org_id, lead_id, direction, attempt_number, provider)
           values (%L, %L, 'outbound', 1, 'teste')$$,
         current_setting('t.org_a'), current_setting('t.lead_b')),
  '23503', null, 'chamada da empresa A não pode apontar para lead da B (chave composta)');

select throws_ok(
  $$update sdr.leads set owner_user_id = 'b0000000-0000-4000-8000-00000000000b'$$,
  '23503', null, 'responsável pelo lead precisa ser membro da empresa');

select results_eq('select name from sdr.organizations', $$values ('Empresa A'::text)$$,
  'usuário A só vê a própria empresa');

select results_eq('select role from sdr.memberships', $$values ('owner'::text)$$,
  'usuário A vê só a própria associação, como owner');

select is_empty(
  format('select 1 from sdr.memberships where org_id = %L', current_setting('t.org_b')),
  'associações da empresa B são invisíveis');

select is_empty(
  $$select 1 from sdr.profiles where id = 'b0000000-0000-4000-8000-00000000000b'$$,
  'perfil de usuário de outra empresa é invisível');

select is_empty(
  format($$update sdr.organizations set name = 'invadida' where id = %L returning id$$,
         current_setting('t.org_b')),
  'não altera dados de outra empresa');

-- Lista de bloqueio
select results_eq('select phone_e164 from sdr.suppression_list',
  $$values ('+5511900000000'::text)$$, 'bloqueio global é visível para todas as empresas');

select throws_ok(
  $$insert into sdr.suppression_list (org_id, phone_e164, reason) values (null, '+5511911112222', 'manual')$$,
  '42501', null, 'empresa não cria bloqueio global');

-- Trilhas imutáveis e tabelas protegidas
insert into sdr.audit_logs (org_id, actor_type, action)
  values (current_setting('t.org_a')::uuid, 'user', 'teste.registro');

select throws_ok('update sdr.audit_logs set action = $$adulterado$$',
  '42501', null, 'auditoria não pode ser alterada');
select throws_ok('delete from sdr.audit_logs', '42501', null, 'auditoria não pode ser apagada');
select throws_ok($$insert into sdr.plans (code, name, monthly_price_cents, included_minutes,
                    max_agents, max_concurrent_calls) values ('x', 'x', 0, 0, 1, 1)$$,
  '42501', null, 'API não cria planos');
select throws_ok($$insert into sdr.organizations (name, slug) values ('Direta', 'direta')$$,
  '42501', null, 'empresa só nasce por create_organization');

-- Sem contexto de empresa: falha fechada
select set_config('app.org_id', '', true);
select is_empty('select 1 from sdr.leads', 'sem empresa ativa, nenhum lead é visível');
select throws_ok(
  format($$insert into sdr.leads (org_id, phone_e164, source)
           values (%L, '+5511933332222', 'manual')$$, current_setting('t.org_a')),
  '42501', null, 'sem empresa ativa, nada é gravado');

select set_config('app.user_id', '', true);
select throws_ok($$select sdr.create_organization('Sem usuário', 'sem-usuario')$$,
  '42501', null, 'sem usuário autenticado, não cria empresa');

-- Empresa B continua intacta
reset role;
select results_eq(
  format('select full_name from sdr.leads where org_id = %L', current_setting('t.org_b')),
  $$values ('Lead da B'::text)$$, 'lead da B permanece intacto');
select results_eq(
  format('select name from sdr.organizations where id = %L', current_setting('t.org_b')),
  $$values ('Empresa B'::text)$$, 'empresa B permanece intacta');

select * from finish();
rollback;
