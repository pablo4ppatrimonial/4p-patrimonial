import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Badge, Card, PageHeader, SkeletonRows, cx, formatDate } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { getOrganization } from "@/lib/org";
import { OPERATION_MANAGERS, type SpinScript } from "@/lib/types";

import { DraftActions, ScriptForm } from "../script-form";

export const metadata = { title: "Roteiro SPIN · AI SDR" };

async function load(orgId: string, scriptId: string): Promise<SpinScript> {
  try {
    return await apiFetch<SpinScript>(
      `/orgs/${encodeURIComponent(orgId)}/spin-scripts/${encodeURIComponent(scriptId)}`,
    );
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 422)) notFound();
    throw err;
  }
}

async function ScriptDetail({ params }: { params: Promise<{ orgId: string; scriptId: string }> }) {
  const { orgId, scriptId } = await params;
  const [script, org] = await Promise.all([load(orgId, scriptId), getOrganization(orgId)]);
  const canEdit = OPERATION_MANAGERS.includes(org.role);
  const mode = script.is_published ? "version" : "update";

  return (
    <>
      <PageHeader
        title={`${script.name} · v${script.version}`}
        description={
          script.is_published
            ? "Versão publicada: é a usada nas ligações e não pode ser alterada. Para mudar, salve uma nova versão."
            : "Rascunho: pode ser alterado à vontade. Publique para que passe a ser usado nas ligações."
        }
        actions={
          canEdit && !script.is_published ? <DraftActions orgId={orgId} scriptId={script.id} /> : undefined
        }
      />
      <Card className="p-4">
        <p className="mb-2 text-xs font-medium uppercase tracking-wider text-zinc-500">Versões</p>
        <ul className="flex flex-wrap gap-2">
          {script.versions.map((v) => (
            <li key={v.id}>
              <Link
                href={`/o/${orgId}/roteiros/${v.id}`}
                aria-current={v.id === script.id ? "page" : undefined}
                title={`Atualizada em ${formatDate(v.updated_at)}`}
                className={cx(
                  "inline-flex items-center gap-2 rounded-lg border px-2.5 py-1 text-sm",
                  v.id === script.id ? "border-indigo-400/40 bg-indigo-500/10 text-indigo-100" : "border-white/10 text-zinc-300 hover:bg-white/[0.04]",
                )}
              >
                v{v.version}
                {v.is_published && <Badge tone="green">Publicada</Badge>}
              </Link>
            </li>
          ))}
        </ul>
      </Card>
      {canEdit ? (
        <ScriptForm key={script.id} orgId={orgId} mode={mode} scriptId={script.id} initial={script} />
      ) : (
        <ReadOnly script={script} />
      )}
    </>
  );
}

function ReadOnly({ script }: { script: SpinScript }) {
  return (
    <Card className="p-5">
      <pre className="whitespace-pre-wrap text-sm text-zinc-300">
        {JSON.stringify(
          {
            empresa: script.company_context,
            cliente_ideal: script.icp,
            etapas: script.stages,
            objecoes: script.objection_handlers,
            assuntos_proibidos: script.forbidden_topics,
          },
          null,
          2,
        )}
      </pre>
    </Card>
  );
}

export default function ScriptPage({ params }: PageProps<"/o/[orgId]/roteiros/[scriptId]">) {
  return (
    <div className="space-y-6">
      <Suspense fallback={<SkeletonRows rows={6} />}>
        <ScriptDetail params={params} />
      </Suspense>
    </div>
  );
}
