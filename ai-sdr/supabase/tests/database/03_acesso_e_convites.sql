-- Cenário: a dona da empresa A convida pessoas; um estranho tenta entrar.
-- Tudo executado como o papel da API (sdr_api).
begin;
select plan(20);

insert into auth.users (id, email, email_confirmed_at) values
  ('a0000000-0000-4000-8000-00000000000a', 'dona@teste.local',      now()),
  ('c0000000-0000-4000-8000-00000000000c', 'convidado@teste.local', now()),
  ('d0000000-0000-4000-8000-00000000000d', 'naoconfirmado@teste.local', null),
  ('e0000000-0000-4000-8000-00000000000e', 'estranho@teste.local',  now());

grant sdr_api to postgres;   -- só dentro desta transação (rollback no fim)
set local role sdr_api;

-- Dona cria a empresa A
select set_config('app.user_id', 'a0000000-0000-4000-8000-00000000000a', true);
select set_config('t.org', sdr.create_organization('Empresa A', 'empresa-a')::text, true);

-- ---------- enter_org ----------
select is(sdr.enter_org(current_setting('t.org')::uuid), 'owner',
  'membro entra na empresa e recebe o próprio papel');
select is(sdr.current_org_id(), current_setting('t.org')::uuid,
  'enter_org ativa a empresa na transação');
select throws_ok(format('select sdr.enter_org(%L)', current_setting('t.org')),
  '42501', 'empresa já ativada nesta transação',
  'não troca de empresa no meio da transação');

-- Convites (a dona está com a empresa ativa)
insert into sdr.invitations (org_id, email, role, token_hash, invited_by, expires_at) values
  (current_setting('t.org')::uuid, 'convidado@teste.local', 'seller',
   extensions.digest('token-convidado-0123456789abcdef0123456789', 'sha256'),
   'a0000000-0000-4000-8000-00000000000a', now() + interval '7 days'),
  (current_setting('t.org')::uuid, 'naoconfirmado@teste.local', 'viewer',
   extensions.digest('token-naoconfirmado-0123456789abcdef012345', 'sha256'),
   'a0000000-0000-4000-8000-00000000000a', now() + interval '7 days');

select throws_ok(
  format($$insert into sdr.invitations (org_id, email, role, token_hash, expires_at)
           values (%L, 'convidado@teste.local', 'admin', extensions.digest('outro-token-0123456789abcdef0123456789', 'sha256'),
                   now() + interval '1 day')$$, current_setting('t.org')),
  '23505', null, 'só um convite pendente por e-mail');
select throws_ok(
  format($$insert into sdr.invitations (org_id, email, role, token_hash, expires_at)
           values (%L, 'x@teste.local', 'owner', extensions.digest('token-owner-0123456789abcdef0123456789', 'sha256'),
                   now() + interval '1 day')$$, current_setting('t.org')),
  '23514', null, 'convite não pode dar papel de owner');

-- ---------- Estranho ----------
select set_config('app.org_id', '', true);
select set_config('app.user_id', 'e0000000-0000-4000-8000-00000000000e', true);

select throws_ok(format('select sdr.enter_org(%L)', current_setting('t.org')),
  '42501', 'sem acesso a esta empresa', 'não membro não entra na empresa');
select throws_ok($$select sdr.enter_org('00000000-0000-4000-8000-000000000000')$$,
  '42501', 'sem acesso a esta empresa', 'empresa inexistente dá o mesmo erro');
select is(sdr.current_org_id(), null, 'tentativa recusada não deixa empresa ativa');
select is_empty('select 1 from sdr.invitations', 'estranho não vê convites');
select throws_ok($$select sdr.accept_invitation('token-convidado-0123456789abcdef0123456789')$$,
  '42501', 'este convite é para outro e-mail', 'convite de outra pessoa é recusado');
select throws_ok($$select sdr.accept_invitation('token-que-nao-existe-0123456789abcdef0123')$$,
  'P0002', 'convite inválido ou expirado', 'token desconhecido é recusado');

-- ---------- E-mail não confirmado ----------
select set_config('app.user_id', 'd0000000-0000-4000-8000-00000000000d', true);
select throws_ok($$select sdr.accept_invitation('token-naoconfirmado-0123456789abcdef012345')$$,
  '42501', 'confirme seu e-mail antes de aceitar o convite', 'exige e-mail confirmado');

-- ---------- Convidado ----------
select set_config('app.user_id', 'c0000000-0000-4000-8000-00000000000c', true);
select is(sdr.accept_invitation('token-convidado-0123456789abcdef0123456789'),
  current_setting('t.org')::uuid, 'convidado aceita e recebe o id da empresa');
select is(sdr.enter_org(current_setting('t.org')::uuid), 'seller',
  'convidado entra com o papel do convite');
select throws_ok($$select sdr.accept_invitation('token-convidado-0123456789abcdef0123456789')$$,
  'P0002', 'convite inválido ou expirado', 'convite não é aceito duas vezes');

-- ---------- Último owner ----------
select set_config('app.org_id', '', true);
select set_config('app.user_id', 'a0000000-0000-4000-8000-00000000000a', true);
select sdr.enter_org(current_setting('t.org')::uuid);

select throws_ok($$update sdr.memberships set role = 'admin'
                   where user_id = 'a0000000-0000-4000-8000-00000000000a'$$,
  '23514', 'a empresa precisa de pelo menos um owner', 'único owner não é rebaixado');
select throws_ok($$delete from sdr.memberships
                   where user_id = 'a0000000-0000-4000-8000-00000000000a'$$,
  '23514', 'a empresa precisa de pelo menos um owner', 'único owner não é removido');
select lives_ok($$update sdr.memberships set role = 'owner'
                  where user_id = 'c0000000-0000-4000-8000-00000000000c'$$,
  'owner promove outro membro a owner');
select lives_ok($$update sdr.memberships set role = 'admin'
                  where user_id = 'a0000000-0000-4000-8000-00000000000a'$$,
  'com dois owners, um pode deixar de ser owner');

reset role;
select lives_ok(format('delete from sdr.organizations where id = %L', current_setting('t.org')),
  'apagar a empresa apaga as associações sem esbarrar na regra do owner');

select * from finish();
rollback;
