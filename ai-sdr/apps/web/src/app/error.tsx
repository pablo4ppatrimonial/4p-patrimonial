"use client";

import Link from "next/link";

import { buttonClass } from "@/components/ui";

/**
 * Erro inesperado ao carregar uma página (em geral, API fora do ar). Em produção
 * o Next esconde a mensagem original; mostramos o código para cruzar com os logs.
 */
export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <div className="max-w-md text-center">
        <h1 className="text-lg font-semibold text-white">Não foi possível carregar esta página</h1>
        <p className="mt-1 text-sm text-zinc-400">
          A API pode estar fora do ar ou com problema. Nenhum dado foi exibido no lugar do que faltou.
        </p>
        {error.digest && <p className="mt-2 font-mono text-xs text-zinc-500">código: {error.digest}</p>}
        <div className="mt-6 flex justify-center gap-2">
          <button type="button" onClick={reset} className={buttonClass("primary")}>
            Tentar de novo
          </button>
          <Link href="/status" className={buttonClass("secondary")}>
            Ver status do sistema
          </Link>
        </div>
      </div>
    </main>
  );
}
