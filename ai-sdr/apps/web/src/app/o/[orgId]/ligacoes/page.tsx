import { Suspense } from "react";

import { DataTable } from "@/components/data-table";
import { EmptyState, PageHeader, SkeletonRows, formatDate } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CALL_STATUS, formatDuration, label } from "@/lib/labels";
import type { Call, Page } from "@/lib/types";

export const metadata = { title: "Ligações · AI SDR" };

async function Calls({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const page = await apiFetch<Page<Call>>(`/orgs/${orgId}/calls?limit=100`);
  if (page.total === 0) {
    return (
      <EmptyState title="Nenhuma ligação ainda">
        As ligações reais começam na Fase 2, com a telefonia configurada. Cada ligação aparece aqui
        com duração, resultado, gravação e transcrição.
      </EmptyState>
    );
  }
  return (
    <DataTable
      rows={page.items}
      total={page.total}
      columns={[
        { header: "Início", cell: (c) => formatDate(c.started_at ?? c.created_at) },
        { header: "Sentido", cell: (c) => (c.direction === "outbound" ? "Saída" : "Entrada") },
        { header: "Situação", cell: (c) => label(CALL_STATUS, c.status) },
        { header: "Duração", cell: (c) => formatDuration(c.billable_seconds), className: "text-right" },
      ]}
    />
  );
}

export default function CallsPage({ params }: PageProps<"/o/[orgId]/ligacoes">) {
  return (
    <>
      <PageHeader title="Ligações" description="Histórico das ligações feitas pelos agentes de IA." />
      <Suspense fallback={<SkeletonRows rows={5} />}>
        <Calls params={params} />
      </Suspense>
    </>
  );
}
