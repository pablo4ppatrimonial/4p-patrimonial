-- ================================================================
-- Teste de supabase/migrations/admin_auth.sql
--
-- Roda num Postgres do Supabase local (nunca em produção). Tudo acontece
-- dentro de uma transação desfeita no final: nada fica gravado.
--
--   cat supabase/tests/admin_auth_test.sql | \
--     docker exec -i <container_db> psql -U postgres -v ON_ERROR_STOP=1 -q
--
-- O script cria versões mínimas das tabelas reais (só as colunas que os
-- testes usam), recria as políticas abertas que existem hoje, aplica a
-- migração e confere o que cada papel consegue fazer.
-- ================================================================
begin;

create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;

-- ── Estado atual simulado ──
create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  email text, nome text, plano text, status text, blocked boolean default false,
  whatsapp text, cidade text, profissao text, patrimonio numeric, updated_at timestamptz
);
alter table public.profiles enable row level security;
create policy "Usuário lê próprio perfil" on public.profiles for select using (auth.uid() = id);
create policy "Usuário atualiza próprio perfil" on public.profiles for update
  using (auth.uid() = id) with check (auth.uid() = id);

create table public.posts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users (id),
  conteudo text not null, fixado boolean not null default false,
  deletado boolean not null default false, likes integer not null default 0,
  is_admin_reply boolean default false, parent_id uuid
);
alter table public.posts enable row level security;
create policy "Alunos leem posts ativos" on public.posts for select
  using (auth.uid() is not null and deletado = false);
create policy "Aluno da like" on public.posts for update
  using (auth.uid() is not null and deletado = false);
revoke update (deletado, fixado, is_admin_reply, parent_id, user_id) on public.posts from authenticated;

create table public.mapa_oportunidades (id serial primary key, titulo text);
alter table public.mapa_oportunidades enable row level security;
create policy "Admin full access mapa_oportunidades" on public.mapa_oportunidades
  for all using (true) with check (true);

create table public.radar_oportunidades (id serial primary key, titulo text, status text);
alter table public.radar_oportunidades enable row level security;
create policy "qualquer um escreve" on public.radar_oportunidades
  for all to anon, authenticated using (true) with check (true);

create table public.configuracoes (chave text primary key, valor text);
alter table public.configuracoes enable row level security;
create policy "Alunos leem configuracoes" on public.configuracoes for select
  using (auth.uid() is not null);

insert into storage.buckets (id, name, public) values ('popups', 'popups', true)
  on conflict (id) do nothing;
create policy "popups_upload" on storage.objects for insert to authenticated
  with check (bucket_id = 'popups');

-- Usuários de teste
insert into auth.users (id, email, aud, role) values
  ('00000000-0000-0000-0000-0000000000a1', 'admin@teste.local', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000b1', 'aluno@teste.local', 'authenticated', 'authenticated'),
  ('00000000-0000-0000-0000-0000000000b2', 'outro@teste.local', 'authenticated', 'authenticated');
insert into public.profiles (id, email, nome, plano, status) values
  ('00000000-0000-0000-0000-0000000000a1', 'admin@teste.local', 'Admin', 'vip', 'ativo'),
  ('00000000-0000-0000-0000-0000000000b1', 'aluno@teste.local', 'Aluno', 'lowticket', 'bloqueado'),
  ('00000000-0000-0000-0000-0000000000b2', 'outro@teste.local', 'Outro', 'lowticket', 'ativo');
update public.profiles set blocked = true where id = '00000000-0000-0000-0000-0000000000b1';
insert into public.posts (id, user_id, conteudo) values
  ('00000000-0000-0000-0000-00000000c001', '00000000-0000-0000-0000-0000000000b2', 'post do outro');
insert into public.radar_oportunidades (titulo, status) values ('aprovada', 'aprovado'), ('pendente', 'pendente');
insert into public.mapa_oportunidades (titulo) values ('mapa');

-- ── Aplica a migração ──
\ir ../migrations/admin_auth.sql

insert into public.admin_users (user_id) values ('00000000-0000-0000-0000-0000000000a1');

select plan(24);

-- ── Anônimo (só a chave pública, sem login) ──
set local role anon;
set local request.jwt.claims = '{"role":"anon"}';

select is((select public.is_admin()), false, 'anon: is_admin() é falso');
select is((select count(*)::int from public.radar_oportunidades), 1, 'anon: radar mostra só aprovadas');
select throws_ok($$insert into public.radar_oportunidades (titulo, status) values ('x', 'aprovado')$$,
  '42501', null, 'anon: não grava no radar');
select is((select count(*)::int from public.mapa_oportunidades), 0, 'anon: não lê mapa_oportunidades');
select throws_ok($$insert into public.mapa_oportunidades (titulo) values ('x')$$,
  '42501', null, 'anon: não grava em mapa_oportunidades');
select throws_ok($$select * from public.admin_users$$, '42501', null, 'anon: não lê admin_users');

-- ── Aluno logado ──
set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-0000000000b1","role":"authenticated"}';

select is((select public.is_admin()), false, 'aluno: is_admin() é falso');
select throws_ok($$select * from public.admin_users$$, '42501', null, 'aluno: não lê admin_users');
select throws_ok($$insert into public.admin_users values ('00000000-0000-0000-0000-0000000000b1')$$,
  '42501', null, 'aluno: não se torna admin');
select lives_ok($$update public.profiles set nome = 'Novo nome', whatsapp = '119' where id = auth.uid()$$,
  'aluno: edita os próprios dados cadastrais');
select throws_ok($$update public.profiles set plano = 'mentoria' where id = auth.uid()$$,
  '42501', null, 'aluno: não muda o próprio plano');
select throws_ok($$update public.profiles set blocked = false, status = 'ativo' where id = auth.uid()$$,
  '42501', null, 'aluno bloqueado: não se desbloqueia');
select is((select count(*)::int from public.profiles), 1, 'aluno: vê só o próprio perfil');
select lives_ok($$update public.posts set likes = likes + 1 where id = '00000000-0000-0000-0000-00000000c001'$$,
  'aluno: curte post de outro');
select throws_ok($$update public.posts set conteudo = 'editado' where id = '00000000-0000-0000-0000-00000000c001'$$,
  '42501', null, 'aluno: não edita post de outro');
select throws_ok($$update public.posts set deletado = true where id = '00000000-0000-0000-0000-00000000c001'$$,
  '42501', null, 'aluno: não apaga post de outro');
-- RLS não dá erro no UPDATE: simplesmente não encontra linhas permitidas.
update public.radar_oportunidades set status = 'aprovado';
reset role;
select is((select count(*)::int from public.radar_oportunidades where status = 'pendente'), 1,
  'aluno: não aprova oportunidade no radar');
set local role authenticated;
select throws_ok($$insert into storage.objects (bucket_id, name) values ('popups', 'x.png')$$,
  '42501', null, 'aluno: não envia imagem para o bucket popups');

-- ── Admin logado ──
set local request.jwt.claims = '{"sub":"00000000-0000-0000-0000-0000000000a1","role":"authenticated"}';

select is((select public.is_admin()), true, 'admin: is_admin() é verdadeiro');
select is((select count(*)::int from public.profiles), 3, 'admin: vê todos os perfis');
select lives_ok($$update public.profiles set plano = 'mentoria', blocked = true
  where id = '00000000-0000-0000-0000-0000000000b1'$$, 'admin: muda plano e bloqueio de aluno');
select lives_ok($$update public.posts set fixado = true where id = '00000000-0000-0000-0000-00000000c001'$$,
  'admin: fixa post');
select lives_ok($$insert into public.radar_oportunidades (titulo, status) values ('nova', 'pendente');
  insert into public.mapa_oportunidades (titulo) values ('novo');
  insert into public.configuracoes values ('k', 'v')$$,
  'admin: grava em radar, mapa e configuracoes');
select lives_ok($$insert into storage.objects (bucket_id, name) values ('popups', 'banner.png')$$,
  'admin: envia imagem para o bucket popups');

select * from finish();
rollback;
