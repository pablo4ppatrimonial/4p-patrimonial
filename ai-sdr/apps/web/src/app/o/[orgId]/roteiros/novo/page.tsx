import { Suspense } from "react";

import { PageHeader, SkeletonRows } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { SpinScriptContent } from "@/lib/types";

import { ScriptForm } from "../script-form";

export const metadata = { title: "Novo roteiro · AI SDR" };

async function NewScript({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  // Modelo com objetivos genéricos; empresa e oferta ficam em branco para a empresa preencher.
  const template = await apiFetch<SpinScriptContent>(
    `/orgs/${encodeURIComponent(orgId)}/spin-scripts/template`,
  );
  return <ScriptForm orgId={orgId} mode="create" scriptId={null} initial={template} />;
}

export default function NewScriptPage({ params }: PageProps<"/o/[orgId]/roteiros/novo">) {
  return (
    <>
      <PageHeader title="Novo roteiro SPIN" description="Começa como rascunho. Publique quando estiver pronto." />
      <Suspense fallback={<SkeletonRows rows={6} />}>
        <NewScript params={params} />
      </Suspense>
    </>
  );
}
