import { Suspense } from "react";

import { DataTable } from "@/components/data-table";
import { Badge, EmptyState, PageHeader, SkeletonRows, formatDate } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { LEAD_STATUS, SOURCE, TEMPERATURE, label } from "@/lib/labels";
import type { Lead, Page } from "@/lib/types";

export const metadata = { title: "Leads · AI SDR" };

async function Leads({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const page = await apiFetch<Page<Lead>>(`/orgs/${orgId}/leads?limit=100`);
  if (page.total === 0) {
    return (
      <EmptyState title="Nenhum lead ainda">
        Os leads chegam pelas integrações (Meta Lead Ads, webhook, planilha), que entram na
        Fase 5. Quando chegarem, aparecem aqui com nota, temperatura e histórico de tentativas.
      </EmptyState>
    );
  }
  return (
    <DataTable
      rows={page.items}
      total={page.total}
      columns={[
        { header: "Nome", cell: (l) => l.full_name ?? "—" },
        { header: "Telefone", cell: (l) => <span className="font-mono text-xs">{l.phone_e164}</span> },
        { header: "Origem", cell: (l) => label(SOURCE, l.source) },
        { header: "Situação", cell: (l) => label(LEAD_STATUS, l.status) },
        {
          header: "Temperatura",
          cell: (l) =>
            l.temperature ? (
              <Badge tone={TEMPERATURE[l.temperature]?.tone}>
                {TEMPERATURE[l.temperature]?.label ?? l.temperature}
              </Badge>
            ) : (
              "—"
            ),
        },
        { header: "Nota", cell: (l) => l.score ?? "—", className: "text-right" },
        { header: "Tentativas", cell: (l) => l.attempts_count, className: "text-right" },
        { header: "Recebido", cell: (l) => formatDate(l.created_at) },
      ]}
    />
  );
}

export default function LeadsPage({ params }: PageProps<"/o/[orgId]/leads">) {
  return (
    <>
      <PageHeader title="Leads" description="Contatos recebidos das campanhas e o que a IA fez com cada um." />
      <Suspense fallback={<SkeletonRows rows={5} />}>
        <Leads params={params} />
      </Suspense>
    </>
  );
}
