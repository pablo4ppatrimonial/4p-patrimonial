import { createServerClient } from "@supabase/ssr";
import { type NextRequest, NextResponse } from "next/server";

import { supabaseConfig } from "@/lib/supabase/config";

/** Páginas abertas a quem não fez login. */
const PUBLIC_PATHS = ["/login", "/cadastro", "/auth/", "/status", "/convites/aceitar"];
/** Páginas que não fazem sentido para quem já está logado. */
const GUEST_ONLY = ["/login", "/cadastro"];

function startsWithAny(path: string, prefixes: string[]): boolean {
  return prefixes.some((p) => path === p || path.startsWith(p.endsWith("/") ? p : `${p}/`));
}

/**
 * Renova a sessão do Supabase a cada requisição (grava os cookies novos na
 * resposta) e manda quem não está logado para o login. A autorização de
 * verdade é feita pela API em cada chamada: aqui é só navegação.
 */
export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request });
  const { url, key } = supabaseConfig();

  const supabase = createServerClient(url, key, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet, headers) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) =>
          response.cookies.set(name, value, options),
        );
        Object.entries(headers ?? {}).forEach(([k, v]) => response.headers.set(k, v));
      },
    },
  });

  // getClaims confere a assinatura do token (renovando-o se preciso).
  const { data } = await supabase.auth.getClaims();
  const loggedIn = Boolean(data?.claims?.sub);
  const path = request.nextUrl.pathname;

  const redirectTo = (target: string) => {
    const redirect = NextResponse.redirect(new URL(target, request.url));
    response.cookies.getAll().forEach((c) => redirect.cookies.set(c));
    return redirect;
  };

  if (path === "/") return redirectTo(loggedIn ? "/empresas" : "/login");
  if (loggedIn && startsWithAny(path, GUEST_ONLY)) return redirectTo("/empresas");
  if (!loggedIn && !startsWithAny(path, PUBLIC_PATHS)) {
    const next = encodeURIComponent(path + request.nextUrl.search);
    return redirectTo(`/login?next=${next}`);
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)"],
};
