import Link from "next/link";

import { buttonClass } from "@/components/ui";

/**
 * 404 geral. Também atende o `notFound()` do layout da empresa (quando a pessoa
 * não é membro), que o `not-found` do próprio segmento não consegue capturar.
 */
export default function NotFound() {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <div className="text-center">
        <h1 className="text-lg font-semibold text-white">Página não encontrada</h1>
        <p className="mt-1 text-sm text-zinc-400">
          O endereço não existe, ou é de uma empresa da qual você não faz parte.
        </p>
        <Link href="/empresas" className={buttonClass("secondary", "mt-6")}>
          Ver minhas empresas
        </Link>
      </div>
    </main>
  );
}
