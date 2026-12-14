-- Garante que nenhuma tabela do schema `sdr` fique sem proteção, inclusive as
-- criadas em migrations futuras.
begin;
select plan(9);

select is(
  (select array_agg(c.relname::text order by c.relname)
     from pg_class c join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'sdr' and c.relkind = 'r'
      and not (c.relrowsecurity and c.relforcerowsecurity)),
  null,
  'toda tabela do schema sdr tem RLS ativo e forçado'
);

select is(
  (select array_agg(c.relname::text order by c.relname)
     from pg_class c join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'sdr' and c.relkind = 'r'
      and not exists (select 1 from pg_policies p
                       where p.schemaname = 'sdr' and p.tablename = c.relname)),
  null,
  'toda tabela do schema sdr tem ao menos uma política'
);

select is(
  (select array_agg(distinct col.table_name::text order by col.table_name::text)
     from information_schema.columns col
     join pg_class c on c.relname = col.table_name
     join pg_namespace n on n.oid = c.relnamespace and n.nspname = 'sdr' and c.relkind = 'r'
    where col.table_schema = 'sdr' and col.column_name = 'org_id'
      and not exists (select 1 from pg_policies p
                       where p.schemaname = 'sdr' and p.tablename = col.table_name
                         and (p.qual like '%current_org_id()%'
                              or p.with_check like '%current_org_id()%'))),
  null,
  'toda tabela com org_id tem política baseada na empresa ativa'
);

select is(
  (select count(*)::int from pg_policies
    where schemaname = 'sdr' and roles <> array['sdr_api']::name[]),
  0,
  'as políticas valem apenas para o papel sdr_api'
);

select is((select rolbypassrls from pg_roles where rolname = 'sdr_api'), false,
  'sdr_api não pode ignorar RLS');
select is((select rolsuper from pg_roles where rolname = 'sdr_api'), false,
  'sdr_api não é superusuário');

select is(
  (select count(*)::int from information_schema.role_table_grants
    where table_schema = 'sdr' and grantee in ('anon', 'authenticated', 'PUBLIC')),
  0,
  'chaves públicas do Supabase (anon/authenticated) não têm acesso a nenhuma tabela'
);

select ok(not has_schema_privilege('anon', 'sdr', 'USAGE')
          and not has_schema_privilege('authenticated', 'sdr', 'USAGE'),
  'anon/authenticated não usam o schema sdr');

select ok(not has_function_privilege('anon', 'sdr.create_organization(text, text)', 'EXECUTE')
          and not has_function_privilege('authenticated', 'sdr.create_organization(text, text)', 'EXECUTE'),
  'anon/authenticated não criam empresas');

select * from finish();
rollback;
