import { signOut } from "@/app/(auth)/actions";
import { apiFetch } from "@/lib/api";
import type { Me } from "@/lib/types";

import { buttonClass } from "./ui";

/** Nome/e-mail do usuário logado e botão de sair. Lê a sessão: use dentro de <Suspense>. */
export async function UserMenu() {
  const me = await apiFetch<Me>("/me");
  return (
    <div className="flex items-center gap-3">
      <div className="hidden text-right sm:block">
        <p className="text-sm text-zinc-200">{me.full_name ?? me.email}</p>
        {me.full_name && <p className="text-xs text-zinc-500">{me.email}</p>}
      </div>
      <form action={signOut}>
        <button type="submit" className={buttonClass("ghost", "px-2.5 py-1.5 text-xs")}>
          Sair
        </button>
      </form>
    </div>
  );
}
