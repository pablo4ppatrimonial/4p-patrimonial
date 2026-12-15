# Painel web (`apps/web`)

Next.js 16 (App Router, Cache Components) em TypeScript e Tailwind. O painel **não tem banco próprio nem regra de negócio**: tudo o que mostra vem da API (`services/api`), que aplica as permissões e o isolamento entre empresas (RLS).

## Login e sessão

- Cadastro, login e saída são *server actions* (`src/app/(auth)/actions.ts`) que chamam o Supabase Auth com `@supabase/ssr`. A sessão fica em cookies `httpOnly`; o navegador não fala direto com o Supabase e a chave anon não vai para o bundle.
- `src/proxy.ts` roda em toda requisição: renova a sessão (`getClaims`, que confere a assinatura do token) e decide o acesso:
  - páginas públicas: `/login`, `/cadastro`, `/auth/*`, `/status`, `/convites/aceitar`;
  - sem sessão, o resto vai para `/login?next=<rota>`; com sessão, `/login` e `/cadastro` vão para `/empresas`.
- Confirmação de e-mail: o link do Supabase aponta para `/auth/confirm`, que aceita tanto `code` (PKCE) quanto `token_hash`. Se falhar, volta para `/login?erro=confirmacao` com a mensagem.
- `next` só aceita caminhos internos (`/...`, nunca `//...`), para não virar redirecionamento aberto.

## Chamadas à API

`src/lib/api.ts` (`apiFetch`) envia o token da sessão como `Authorization: Bearer` para `API_INTERNAL_URL`, só no servidor. Comportamento:

| Resposta | O que o painel faz |
|---|---|
| 401 ou sem sessão | manda para `/login` |
| 404/422 em `/orgs/{id}` | página "não encontrada" (a API devolve 404 também para quem não é membro, para não revelar que a empresa existe) |
| 4xx com `detail` | mostra a mensagem ao usuário |
| API fora do ar | página de erro em português com "Tentar de novo" e link para `/status`, sem dados inventados |

## Rotas

| Rota | Conteúdo |
|---|---|
| `/empresas` | empresas do usuário e criação de empresa (quem cria vira proprietário) |
| `/o/{orgId}` | visão geral: contagens reais e primeiros passos |
| `/o/{orgId}/leads`, `campanhas`, `ligacoes`, `agentes` | listas da API (até 100 itens, com o total). Vazias até as fases que as alimentam |
| `/o/{orgId}/roteiros`, `roteiros/novo`, `roteiros/{id}` | roteiros SPIN: lista, criação, edição do rascunho, publicação e novas versões (ver `spin.md`). Proprietário, administrador e gestor editam; os demais só leem |
| `/o/{orgId}/equipe` | membros, papéis, convites |
| `/o/{orgId}/auditoria` | trilha de auditoria (só proprietário e administrador; ver `seguranca.md`) |
| `/convites/aceitar#token=...` | aceite de convite |
| `/status` | saúde da API, do Postgres e do Redis |

## Equipe e convites

- Quem pode gerenciar a equipe: proprietário e administrador. O painel só mostra os controles permitidos (mesmas regras de `sdr_api/orgs/permissions.py`), mas **quem decide é a API**: se ela recusar, a mensagem aparece e o seletor volta ao valor anterior.
- O link do convite aparece **uma vez**, logo após criar (o banco guarda só o hash). O token vai no fragmento (`#token=`), que não é enviado a servidores nem fica em logs de acesso. A página de aceite guarda o token no `localStorage` (o login troca de página e o fragmento se perderia), tira-o da barra de endereço e o apaga quando a API confirma o aceite.
- Envio automático do convite por e-mail ainda não existe: o gestor copia o link.

## Testes

- `pnpm lint`, `pnpm typecheck` e `pnpm build` rodam no CI.
- O fluxo completo foi validado no navegador (Playwright) contra Supabase Auth, Postgres e API reais: rota protegida, cadastro, criação de empresa, listas, convite, aceite com conta nova, vendedor sem acesso à gestão, troca de papel, empresa alheia (404), remoção (perde acesso) e saída.
