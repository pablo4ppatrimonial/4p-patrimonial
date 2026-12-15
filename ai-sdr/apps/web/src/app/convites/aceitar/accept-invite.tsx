"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useActionState, useEffect, useSyncExternalStore } from "react";

import { SubmitButton } from "@/components/submit-button";
import { ErrorNotice, buttonClass } from "@/components/ui";

import { type AcceptState, acceptInvitation } from "./actions";

const STORAGE_KEY = "ai-sdr:convite";
const NEXT = encodeURIComponent("/convites/aceitar");

/**
 * O token vem no fragmento do link (#token=...), que o navegador não envia ao
 * servidor. Ele é guardado neste navegador até a pessoa entrar ou criar conta
 * (o login troca de página e o fragmento se perderia).
 */
function tokenFromHash(): string | null {
  return new URLSearchParams(window.location.hash.slice(1)).get("token");
}

function subscribe(onChange: () => void) {
  // Guarda o token do link e tira-o da barra de endereço (e do histórico).
  const fromHash = tokenFromHash();
  if (fromHash) {
    localStorage.setItem(STORAGE_KEY, fromHash);
    history.replaceState(null, "", window.location.pathname);
    onChange();
  }
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/** `undefined` enquanto renderiza no servidor; `null` quando não há convite. */
function useInviteToken(): string | null | undefined {
  return useSyncExternalStore(
    subscribe,
    () => tokenFromHash() ?? localStorage.getItem(STORAGE_KEY),
    () => undefined,
  );
}

export function AcceptInvite({ email }: { email: string | null }) {
  const token = useInviteToken();
  const [state, action] = useActionState<AcceptState, FormData>(acceptInvitation, {});
  const router = useRouter();

  // O token só é apagado depois que a API aceitou o convite: se falhar
  // (ex.: entrou com outro e-mail), a pessoa pode trocar de conta e tentar de novo.
  useEffect(() => {
    if (!state.orgId) return;
    localStorage.removeItem(STORAGE_KEY);
    router.replace(`/o/${state.orgId}?convite=aceito`);
  }, [state.orgId, router]);

  if (token === undefined) return <p className="text-sm text-zinc-500">Carregando…</p>;
  if (!token) {
    return (
      <p className="text-sm text-zinc-400">
        Nenhum convite encontrado. Abra de novo o link que você recebeu.
      </p>
    );
  }
  if (!email) {
    return (
      <div className="space-y-4">
        <p className="text-sm text-zinc-300">
          Para aceitar, entre ou crie sua conta <strong>com o e-mail que recebeu o convite</strong>.
        </p>
        <div className="flex gap-2">
          <Link href={`/login?next=${NEXT}`} className={buttonClass("primary")}>
            Entrar
          </Link>
          <Link href={`/cadastro?next=${NEXT}`} className={buttonClass("secondary")}>
            Criar conta
          </Link>
        </div>
      </div>
    );
  }
  return (
    <form action={action} className="space-y-4">
      <input type="hidden" name="token" value={token} />
      <p className="text-sm text-zinc-300">
        Você está entrando como <strong>{email}</strong>.
      </p>
      {state.error && <ErrorNotice>{state.error}</ErrorNotice>}
      {state.orgId ? (
        <p className="text-sm text-emerald-400">Convite aceito. Abrindo a empresa…</p>
      ) : (
        <SubmitButton pendingText="Aceitando…">Aceitar convite</SubmitButton>
      )}
    </form>
  );
}
