import Link from "next/link";

import { buttonClass } from "@/components/ui";

export default function OrgNotFound() {
  return (
    <div className="py-16 text-center">
      <h1 className="text-lg font-semibold text-white">Empresa não encontrada</h1>
      <p className="mt-1 text-sm text-zinc-400">
        Ela não existe ou você não faz parte dela.
      </p>
      <Link href="/empresas" className={buttonClass("secondary", "mt-6")}>
        Ver minhas empresas
      </Link>
    </div>
  );
}
