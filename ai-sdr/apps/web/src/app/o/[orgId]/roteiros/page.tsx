import Link from "next/link";
import { Suspense } from "react";

import { DataTable } from "@/components/data-table";
import { Badge, EmptyState, PageHeader, SkeletonRows, buttonClass, formatDate } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { SpinScriptList } from "@/lib/types";

export const metadata = { title: "Roteiros SPIN · AI SDR" };

async function Scripts({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const list = await apiFetch<SpinScriptList>(`/orgs/${encodeURIComponent(orgId)}/spin-scripts`);
  const newButton = list.can_edit && (
    <Link href={`/o/${orgId}/roteiros/novo`} className={buttonClass("primary")}>
      Novo roteiro
    </Link>
  );
  return (
    <>
      <div className="flex justify-end">{newButton}</div>
      {list.items.length === 0 ? (
        <EmptyState title="Nenhum roteiro ainda">
          O roteiro diz ao agente o que a empresa vende e o que descobrir em cada etapa SPIN
          (Situação, Problema, Implicação e Necessidade de solução).
        </EmptyState>
      ) : (
        <DataTable
          rows={list.items}
          total={list.items.length}
          columns={[
            {
              header: "Nome",
              cell: (s) => (
                <Link href={`/o/${orgId}/roteiros/${s.id}`} className="text-indigo-300 hover:text-indigo-200">
                  {s.name}
                </Link>
              ),
            },
            { header: "Versão", cell: (s) => `v${s.version}` },
            {
              header: "Situação",
              cell: (s) => (s.is_published ? <Badge tone="green">Publicada</Badge> : <Badge>Rascunho</Badge>),
            },
            { header: "Atualizado", cell: (s) => formatDate(s.updated_at) },
          ]}
        />
      )}
    </>
  );
}

export default function ScriptsPage({ params }: PageProps<"/o/[orgId]/roteiros">) {
  return (
    <>
      <PageHeader
        title="Roteiros SPIN"
        description="O que o agente precisa descobrir em cada ligação. Só a versão publicada é usada; para mudar, crie uma nova versão."
      />
      <Suspense fallback={<SkeletonRows rows={3} />}>
        <Scripts params={params} />
      </Suspense>
    </>
  );
}
