# Acesso dos painéis de administrador

Os painéis `admin/index.html`, `admin/mentoria.html` e `admin/radar.html` usam
login por **e-mail e senha** (Supabase Auth). O banco só libera as
operações de admin para quem estiver na tabela `public.admin_users`.

Nenhuma chave secreta vai para o navegador. Os painéis usam a chave pública
(`anon`), a mesma das páginas dos alunos.

## Como funciona

| Parte | O que faz |
|---|---|
| `public.admin_users` | Lista de quem é administrador. O navegador não lê nem altera esta tabela. |
| `public.is_admin()` | Diz se o usuário logado é admin. As regras do banco (RLS) e os painéis usam esta função. |
| Política `Admin acesso total` | Dá ao admin leitura e escrita nas tabelas dos painéis. |
| Gatilho `profiles_guard_update` | O aluno só pode alterar nome, WhatsApp, cidade, profissão e patrimônio no próprio perfil. Não pode alterar o plano, o status nem o bloqueio. |
| Gatilho `posts_guard_update` | O aluno só pode alterar as curtidas de um post. |
| Edge Function `admin-users` | Cria usuário, gera link de acesso e bloqueia ou desbloqueia contas. Usa a chave `service_role`, que fica só no servidor. Só atende um admin logado. |

## Como ativar (uma vez)

**A ordem importa.** Enquanto os passos 1 a 3 não estiverem prontos, os
painéis não conseguem entrar.

1. **Banco:** no SQL Editor do Supabase, execute
   `supabase/migrations/admin_auth.sql` inteiro (Run all). Pode ser
   executado mais de uma vez.
2. **Conta do admin:** em Authentication → Users → Add user, crie a conta
   (e-mail e senha forte) de cada administrador. Depois execute no SQL Editor,
   trocando o e-mail:
   ```sql
   insert into public.admin_users (user_id)
   select id from auth.users where email = 'seu-email@exemplo.com'
   on conflict do nothing;
   ```
3. **Função:** publique as funções. Pelo terminal:
   ```bash
   supabase functions deploy admin-users --project-ref vfmtntdaohuwitajxyqc
   supabase functions deploy kiwify-webhook --project-ref vfmtntdaohuwitajxyqc --no-verify-jwt
   ```
   O `kiwify-webhook` usa `--no-verify-jwt` porque a Kiwify não envia token
   do Supabase. Use a mesma opção da publicação atual.

   Opcional: defina `SITE_URL` em Edge Functions → Secrets se o site não
   estiver em `https://4p-patrimonial.vercel.app`. Esse endereço é o destino
   dos links de acesso.
4. **Site:** publique o site (Vercel) com os painéis novos.
5. **Troque a chave `service_role`** em Settings → API. A chave antiga
   continua no histórico do git e no código já publicado, então ela deve ser
   considerada vazada. As Edge Functions recebem a chave nova
   automaticamente. O scraper de leilões também usa essa chave: atualize o
   segredo `SUPABASE_SERVICE_KEY` em GitHub → Settings → Secrets and
   variables → Actions.

## Testes

`supabase/tests/admin_auth_test.sql` testa a migração num Postgres do
Supabase **local**. Ele simula as tabelas e as regras de hoje, aplica a
migração e confere o que o visitante, o aluno e o admin conseguem fazer. Tudo
roda dentro de uma transação desfeita no final.

```bash
cat supabase/tests/admin_auth_test.sql   # instruções no topo do arquivo
```
