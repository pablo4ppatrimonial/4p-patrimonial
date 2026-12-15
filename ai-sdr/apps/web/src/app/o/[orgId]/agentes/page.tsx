import { Suspense } from "react";

import { DataTable } from "@/components/data-table";
import { EmptyState, PageHeader, SkeletonRows, formatDate } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { AGENT_STATUS, label } from "@/lib/labels";
import type { Agent, Page } from "@/lib/types";

export const metadata = { title: "Agentes de IA · AI SDR" };

async function Agents({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const page = await apiFetch<Page<Agent>>(`/orgs/${orgId}/agents?limit=100`);
  if (page.total === 0) {
    return (
      <EmptyState title="Nenhum agente ainda">
        O agente é a IA que liga: voz, roteiro SPIN, regras de qualificação e horários. A criação
        de agentes chega na Fase 2.
      </EmptyState>
    );
  }
  return (
    <DataTable
      rows={page.items}
      total={page.total}
      columns={[
        { header: "Nome", cell: (a) => a.name },
        { header: "Situação", cell: (a) => label(AGENT_STATUS, a.status) },
        { header: "Modo de voz", cell: (a) => (a.voice_mode === "realtime" ? "Tempo real" : "Cascata") },
        { header: "Criado", cell: (a) => formatDate(a.created_at) },
      ]}
    />
  );
}

export default function AgentsPage({ params }: PageProps<"/o/[orgId]/agentes">) {
  return (
    <>
      <PageHeader title="Agentes de IA" description="As IAs que fazem as ligações desta empresa." />
      <Suspense fallback={<SkeletonRows rows={3} />}>
        <Agents params={params} />
      </Suspense>
    </>
  );
}
