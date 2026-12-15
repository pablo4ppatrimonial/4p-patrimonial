import { Suspense } from "react";

import { DataTable } from "@/components/data-table";
import { EmptyState, PageHeader, SkeletonRows, formatDate } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CAMPAIGN_STATUS, SOURCE, label } from "@/lib/labels";
import type { Campaign, Page } from "@/lib/types";

export const metadata = { title: "Campanhas · AI SDR" };

async function Campaigns({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const page = await apiFetch<Page<Campaign>>(`/orgs/${orgId}/campaigns?limit=100`);
  if (page.total === 0) {
    return (
      <EmptyState title="Nenhuma campanha ainda">
        Uma campanha liga uma origem de leads a um agente de IA. O cadastro de campanhas chega
        junto com as integrações, na Fase 5.
      </EmptyState>
    );
  }
  return (
    <DataTable
      rows={page.items}
      total={page.total}
      columns={[
        { header: "Nome", cell: (c) => c.name },
        { header: "Origem", cell: (c) => label(SOURCE, c.source) },
        { header: "Situação", cell: (c) => label(CAMPAIGN_STATUS, c.status) },
        { header: "Criada", cell: (c) => formatDate(c.created_at) },
      ]}
    />
  );
}

export default function CampaignsPage({ params }: PageProps<"/o/[orgId]/campanhas">) {
  return (
    <>
      <PageHeader title="Campanhas" description="De onde vêm os leads e qual agente liga para eles." />
      <Suspense fallback={<SkeletonRows rows={4} />}>
        <Campaigns params={params} />
      </Suspense>
    </>
  );
}
