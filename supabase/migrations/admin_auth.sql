-- ================================================================
-- admin_auth.sql — Acesso de administrador por login (sem service_role no navegador)
-- Execute no SQL Editor do Supabase Dashboard (Run all). Pode ser executado
-- mais de uma vez.
--
-- Antes: os painéis admin/*.html usavam a chave service_role direto no
-- navegador e uma senha conferida no próprio JavaScript. Qualquer visitante
-- podia copiar a chave e ter acesso total ao banco.
--
-- Agora: o administrador entra com e-mail e senha (Supabase Auth). O banco
-- só libera as operações de admin para quem está na tabela admin_users.
-- As operações de Auth (criar usuário, link mágico, bloquear) passam pela
-- Edge Function admin-users, que guarda a service_role no servidor.
--
-- Depois de executar, cadastre os administradores (ver final do arquivo).
-- ================================================================

-- ── 1. QUEM É ADMIN ──
create table if not exists public.admin_users (
  user_id    uuid        primary key references auth.users (id) on delete cascade,
  created_at timestamptz not null default now()
);

-- Ninguém do lado do navegador lê ou altera esta tabela; só is_admin() consulta.
alter table public.admin_users enable row level security;
revoke all on public.admin_users from anon, authenticated;

create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.admin_users where user_id = auth.uid()
  );
$$;

revoke all on function public.is_admin() from public;
grant execute on function public.is_admin() to anon, authenticated;

-- ── 2. ACESSO TOTAL DO ADMIN ÀS TABELAS DOS PAINÉIS ──
-- Tabelas que não existirem no projeto são ignoradas.
do $$
declare
  t text;
begin
  foreach t in array array[
    'aulas_config', 'aulas_mentoria', 'casos_reais', 'configuracoes',
    'encontros', 'mapa_oportunidades', 'modulos_mentoria', 'notificacoes',
    'popup_views', 'popups', 'posts', 'profiles', 'radar_interesses',
    'radar_oportunidades', 'ranking_comprovantes'
  ] loop
    if to_regclass('public.' || t) is null then
      raise notice 'Tabela public.% não existe, ignorada', t;
      continue;
    end if;
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "Admin acesso total" on public.%I', t);
    execute format(
      'create policy "Admin acesso total" on public.%I for all to authenticated '
      'using (public.is_admin()) with check (public.is_admin())', t);
  end loop;
end $$;

-- ── 3. REMOVE POLÍTICAS QUE LIBERAVAM TUDO PARA QUALQUER UM ──
-- "using (true)" sem "to service_role" vale também para anon e authenticated:
-- qualquer visitante com a chave pública podia ler e alterar estas tabelas.
-- A service_role ignora RLS, então estas políticas nunca foram necessárias.
do $$
begin
  if to_regclass('public.mapa_oportunidades') is not null then
    drop policy if exists "Admin full access mapa_oportunidades" on public.mapa_oportunidades;
  end if;
  if to_regclass('public.aulas_mentoria') is not null then
    drop policy if exists "Admin full access aulas_mentoria" on public.aulas_mentoria;
  end if;
  if to_regclass('public.ranking_comprovantes') is not null then
    drop policy if exists "Service role full access" on public.ranking_comprovantes;
  end if;
end $$;

-- ── 4. RADAR: o painel usava a chave pública para gravar ──
-- As políticas atuais de radar_oportunidades não estão no repositório e
-- permitiam escrita com a chave pública. Recria do zero: qualquer visitante
-- lê oportunidades aprovadas (a página /radar funciona sem login) e só o
-- admin altera.
do $$
declare
  p record;
begin
  if to_regclass('public.radar_oportunidades') is null then
    return;
  end if;
  for p in
    select policyname from pg_policies
    where schemaname = 'public' and tablename = 'radar_oportunidades'
  loop
    execute format('drop policy %I on public.radar_oportunidades', p.policyname);
  end loop;

  create policy "Publico le oportunidades aprovadas"
    on public.radar_oportunidades for select
    to anon, authenticated
    using (status = 'aprovado');

  create policy "Admin acesso total"
    on public.radar_oportunidades for all
    to authenticated
    using (public.is_admin()) with check (public.is_admin());
end $$;

-- ── 5. PROFILES: aluno não pode mudar o próprio plano ──
-- A política "Usuário atualiza próprio perfil" deixa o aluno alterar qualquer
-- coluna da própria linha, inclusive plano, status e blocked. Este gatilho
-- só permite ao aluno mudar os dados cadastrais que as páginas usam.
create or replace function public.profiles_guard_update()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  permitidas text[] := array['nome', 'whatsapp', 'cidade', 'profissao', 'patrimonio', 'updated_at'];
begin
  if current_user in ('anon', 'authenticated') and not public.is_admin() then
    if (to_jsonb(new) - permitidas) is distinct from (to_jsonb(old) - permitidas) then
      raise exception 'Sem permissão para alterar estes campos do perfil'
        using errcode = '42501';
    end if;
  end if;
  return new;
end;
$$;

do $$
begin
  if to_regclass('public.profiles') is not null then
    drop trigger if exists profiles_guard_update on public.profiles;
    create trigger profiles_guard_update
      before update on public.profiles
      for each row execute function public.profiles_guard_update();
  end if;
end $$;

-- ── 6. POSTS: aluno só pode mudar curtidas ──
-- O "revoke update (deletado, fixado, ...)" de security_rls.sql não tem efeito:
-- o Supabase concede UPDATE na tabela inteira, e revogar colunas não retira
-- uma concessão de tabela. Na prática qualquer aluno podia editar, apagar ou
-- fixar o post de outro. Este gatilho só deixa o aluno mudar "likes".
create or replace function public.posts_guard_update()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if current_user in ('anon', 'authenticated') and not public.is_admin() then
    if (to_jsonb(new) - 'likes') is distinct from (to_jsonb(old) - 'likes') then
      raise exception 'Sem permissão para alterar este post'
        using errcode = '42501';
    end if;
  end if;
  return new;
end;
$$;

do $$
begin
  if to_regclass('public.posts') is not null then
    drop trigger if exists posts_guard_update on public.posts;
    create trigger posts_guard_update
      before update on public.posts
      for each row execute function public.posts_guard_update();
  end if;
end $$;

-- ── 7. STORAGE: upload de imagens só para admin ──
-- Antes qualquer aluno logado podia enviar arquivos para o bucket popups.
do $$
begin
  if to_regclass('storage.objects') is null then
    return;
  end if;
  drop policy if exists "popups_upload" on storage.objects;
  drop policy if exists "Admin gerencia imagens dos paineis" on storage.objects;
  create policy "Admin gerencia imagens dos paineis"
    on storage.objects for all
    to authenticated
    using (bucket_id in ('popups', 'mentoria-mapa') and public.is_admin())
    with check (bucket_id in ('popups', 'mentoria-mapa') and public.is_admin());
end $$;

-- ── 8. CADASTRAR ADMINISTRADORES ──
-- O administrador precisa ter uma conta no Supabase Auth (Authentication →
-- Users → Add user, com e-mail e senha). Depois execute, trocando o e-mail:
--
--   insert into public.admin_users (user_id)
--   select id from auth.users where email = 'seu-email@exemplo.com'
--   on conflict do nothing;
--
-- Para remover um administrador:
--
--   delete from public.admin_users
--   where user_id = (select id from auth.users where email = 'seu-email@exemplo.com');
