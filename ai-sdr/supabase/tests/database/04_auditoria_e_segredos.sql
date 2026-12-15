-- Cenário: ações sensíveis em duas empresas geram trilha de auditoria;
-- segredos em texto puro são recusados. Tudo como o papel da API (sdr_api).
begin;
select plan(23);

insert into auth.users (id, email, email_confirmed_at) values
  ('a0000000-0000-4000-8000-00000000000a', 'dona-a@teste.local', now()),
  ('b0000000-0000-4000-8000-00000000000b', 'dona-b@teste.local', now()),
  ('c0000000-0000-4000-8000-00000000000c', 'convidado@teste.local', now());

grant sdr_api to postgres;
set local role sdr_api;

-- Contexto de requisição, como a API define.
select set_config('app.request_id', 'req-teste-123', true);
select set_config('app.client_ip', '203.0.113.7', true);

-- Empresa B (outra dona)
select set_config('app.user_id', 'b0000000-0000-4000-8000-00000000000b', true);
select set_config('t.org_b', sdr.create_organization('Empresa B', 'empresa-b')::text, true);

-- Empresa A
select set_config('app.user_id', 'a0000000-0000-4000-8000-00000000000a', true);
select set_config('t.org', sdr.create_organization('Empresa A', 'empresa-a')::text, true);
select sdr.enter_org(current_setting('t.org')::uuid);

-- ---------- Criação da empresa ----------
select is(
  (select count(*)::int from sdr.audit_logs where action = 'organizations.insert'), 1,
  'criação da empresa registrada (e só a da empresa ativa é visível)');
select results_eq(
  $$select actor_type, actor_user_id, ip, request_id from sdr.audit_logs
     where action = 'organizations.insert'$$,
  $$values ('user'::text, 'a0000000-0000-4000-8000-00000000000a'::uuid,
            '203.0.113.7'::inet, 'req-teste-123'::text)$$,
  'auditoria guarda quem, de qual IP e em qual requisição');
select is(
  (select count(*)::int from sdr.audit_logs
    where action = 'memberships.insert' and diff -> 'novo' ->> 'role' = 'owner'), 1,
  'entrada da dona como owner registrada');

-- ---------- Convite: hash do token fica fora ----------
insert into sdr.invitations (org_id, email, role, token_hash, invited_by, expires_at) values
  (current_setting('t.org')::uuid, 'convidado@teste.local', 'seller',
   extensions.digest('token-convidado-0123456789abcdef0123456789', 'sha256'),
   'a0000000-0000-4000-8000-00000000000a', now() + interval '7 days');
select is(
  (select count(*)::int from sdr.audit_logs where action = 'invitations.insert'), 1,
  'convite registrado');
select ok(
  (select not (diff -> 'novo' ? 'token_hash') and diff -> 'novo' ->> 'email' = 'convidado@teste.local'
     from sdr.audit_logs where action = 'invitations.insert'),
  'hash do token do convite não entra na auditoria');

-- ---------- Aceite (função do banco, sem empresa ativa) ----------
select set_config('app.org_id', '', true);
select set_config('app.user_id', 'c0000000-0000-4000-8000-00000000000c', true);
select sdr.accept_invitation('token-convidado-0123456789abcdef0123456789');

select set_config('app.user_id', 'a0000000-0000-4000-8000-00000000000a', true);
select sdr.enter_org(current_setting('t.org')::uuid);
select is(
  (select actor_user_id from sdr.audit_logs
    where action = 'memberships.insert' and entity_id = 'c0000000-0000-4000-8000-00000000000c'),
  'c0000000-0000-4000-8000-00000000000c'::uuid,
  'aceite de convite registrado em nome de quem aceitou');
select ok(
  exists (select 1 from sdr.audit_logs where action = 'invitations.update'
           and diff -> 'alteracoes' ? 'accepted_at'),
  'convite marcado como aceito aparece com o campo alterado');

-- ---------- Troca de papel: diff só do que mudou ----------
update sdr.memberships set role = 'viewer'
 where org_id = current_setting('t.org')::uuid
   and user_id = 'c0000000-0000-4000-8000-00000000000c';
select is(
  (select diff from sdr.audit_logs where action = 'memberships.update'),
  '{"alteracoes": {"role": {"de": "seller", "para": "viewer"}}}'::jsonb,
  'troca de papel registra de/para');

-- Update sem mudança real não gera linha.
update sdr.memberships set role = 'viewer'
 where org_id = current_setting('t.org')::uuid
   and user_id = 'c0000000-0000-4000-8000-00000000000c';
select is(
  (select count(*)::int from sdr.audit_logs where action = 'memberships.update'), 1,
  'update sem mudança não gera auditoria');

-- ---------- Remoção ----------
delete from sdr.memberships
 where org_id = current_setting('t.org')::uuid
   and user_id = 'c0000000-0000-4000-8000-00000000000c';
select is(
  (select diff -> 'anterior' ->> 'role' from sdr.audit_logs where action = 'memberships.delete'),
  'viewer', 'remoção registra o estado anterior');

-- ---------- Segredos ----------
select throws_ok(
  format($$insert into sdr.secrets (org_id, kind, ciphertext, key_version)
           values (%L, 'twilio_auth_token', convert_to('minha-senha-em-texto-puro', 'UTF8'), 1)$$,
         current_setting('t.org')),
  '23514', null, 'segredo em texto puro é recusado pelo banco');
select throws_ok(
  format($$insert into sdr.secrets (org_id, kind, ciphertext, key_version)
           values (%L, 'Tipo Inválido', '\x01'::bytea || extensions.gen_random_bytes(100), 1)$$,
         current_setting('t.org')),
  '23514', null, 'tipo de segredo fora do padrão é recusado');

insert into sdr.secrets (id, org_id, kind, ciphertext, key_version) values
  ('5e000000-0000-4000-8000-000000000001', current_setting('t.org')::uuid, 'twilio_auth_token',
   '\x01'::bytea || extensions.gen_random_bytes(100), 1);
select ok(
  (select diff -> 'novo' ->> 'kind' = 'twilio_auth_token' and not (diff -> 'novo' ? 'ciphertext')
     from sdr.audit_logs where action = 'secrets.insert'),
  'criação de segredo registrada sem o texto cifrado');

update sdr.secrets set ciphertext = '\x01'::bytea || extensions.gen_random_bytes(100)
 where id = '5e000000-0000-4000-8000-000000000001';
select is(
  (select diff from sdr.audit_logs where action = 'secrets.update'),
  '{"alteracoes": {"campos_protegidos": "alterados"}}'::jsonb,
  'troca do valor do segredo é registrada sem mostrar o valor');

-- ---------- Imutabilidade e isolamento da trilha ----------
select throws_ok('update sdr.audit_logs set action = ''apagado''', '42501', null,
  'API não altera a auditoria');
select throws_ok('delete from sdr.audit_logs', '42501', null,
  'API não apaga a auditoria');
select throws_ok(
  format($$insert into sdr.audit_logs (org_id, actor_type, action) values (%L, 'user', 'forjado')$$,
         current_setting('t.org_b')),
  '42501', null, 'API não grava auditoria em outra empresa');
select is(
  (select count(*)::int from sdr.audit_logs where org_id = current_setting('t.org_b')::uuid), 0,
  'auditoria de outra empresa não é visível');

-- ---------- Rotação: lista só ids de empresa com chave antiga ----------
select results_eq('select sdr.orgs_with_secrets_below(2)',
  format('values (%L::uuid)', current_setting('t.org')),
  'rotação encontra empresas com segredos na versão antiga');
select is_empty('select sdr.orgs_with_secrets_below(1)',
  'nenhuma empresa abaixo da versão 1');

-- ---------- Sem usuário: ator é o sistema ----------
select set_config('app.user_id', '', true);
update sdr.organizations set timezone = 'America/Manaus' where id = current_setting('t.org')::uuid;
select is(
  (select actor_type from sdr.audit_logs where action = 'organizations.update'), 'system',
  'mudança feita por processo do sistema aparece como system');

-- ---------- Exclusão da empresa ----------
reset role;
delete from sdr.organizations where id = current_setting('t.org')::uuid;
select is(
  (select count(*)::int from sdr.audit_logs
    where action = 'organizations.delete' and diff ->> 'empresa' = current_setting('t.org')
      and org_id is null), 1,
  'exclusão da empresa registrada uma vez (sem uma linha por filho)');
select is(
  (select count(*)::int from sdr.audit_logs where action in ('memberships.delete', 'secrets.delete')
     and created_at = now()), 1,  -- só linhas desta transação (o banco pode ter outras)
  'filhos apagados em cascata não geram linhas (só a remoção feita antes)');

select * from finish();
rollback;
