import Link from "next/link";
import { Suspense } from "react";

import { Card, EmptyState, ErrorNotice, PageHeader, SkeletonRows, buttonClass, formatDate } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { actorLabel, auditSummary, auditTitle } from "@/lib/audit";
import type { AuditPage } from "@/lib/types";

export const metadata = { title: "Auditoria · AI SDR" };

async function AuditList({ params, searchParams }: PageProps<"/o/[orgId]/auditoria">) {
  const { orgId } = await params;
  const before = (await searchParams).antes;
  const query = typeof before === "string" && /^\d+$/.test(before) ? `&before_id=${before}` : "";

  let page: AuditPage;
  try {
    page = await apiFetch<AuditPage>(`/orgs/${orgId}/audit-logs?limit=50${query}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 403) {
      return <ErrorNotice>Só proprietários e administradores veem a auditoria.</ErrorNotice>;
    }
    throw err;
  }

  if (page.items.length === 0) {
    return <EmptyState title="Nada registrado ainda">As ações sensíveis desta empresa aparecem aqui.</EmptyState>;
  }

  return (
    <div className="space-y-4">
      <Card className="divide-y divide-white/5 p-0">
        {page.items.map((entry) => {
          const summary = auditSummary(entry);
          return (
            <div key={entry.id} className="px-5 py-3.5">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <p className="text-sm text-zinc-100">
                  <span className="font-medium">{auditTitle(entry)}</span>
                  {summary && <span className="text-zinc-400"> · {summary}</span>}
                </p>
                <time className="text-xs text-zinc-500" dateTime={entry.created_at}>
                  {formatDate(entry.created_at)}
                </time>
              </div>
              <p className="mt-0.5 text-xs text-zinc-500">
                por <span className="text-zinc-300">{actorLabel(entry)}</span>
                {entry.actor_type === "user" && entry.actor_email && entry.actor_name && ` (${entry.actor_email})`}
                {entry.ip && <> · IP <span className="font-mono">{entry.ip}</span></>}
              </p>
              <details className="mt-1.5 text-xs text-zinc-500">
                <summary className="cursor-pointer select-none hover:text-zinc-300">Detalhes</summary>
                <dl className="mt-2 grid gap-1 sm:grid-cols-[9rem_1fr]">
                  <dt>Registro</dt>
                  <dd className="font-mono">#{entry.id}</dd>
                  <dt>Item</dt>
                  <dd className="font-mono break-all">{entry.entity_type}/{entry.entity_id ?? "—"}</dd>
                  <dt>Requisição</dt>
                  <dd className="font-mono break-all">{entry.request_id ?? "—"}</dd>
                </dl>
                <pre className="mt-2 overflow-x-auto rounded-lg bg-black/30 p-3 font-mono text-[11px] text-zinc-300">
                  {JSON.stringify(entry.diff, null, 2)}
                </pre>
              </details>
            </div>
          );
        })}
      </Card>
      <div className="flex justify-end gap-2">
        {query && (
          <Link href={`/o/${orgId}/auditoria`} className={buttonClass("secondary")}>
            Mais recentes
          </Link>
        )}
        {page.next_before_id && (
          <Link href={`/o/${orgId}/auditoria?antes=${page.next_before_id}`} className={buttonClass("secondary")}>
            Mais antigos
          </Link>
        )}
      </div>
    </div>
  );
}

export default function AuditoriaPage(props: PageProps<"/o/[orgId]/auditoria">) {
  return (
    <>
      <PageHeader
        title="Auditoria"
        description="Registro imutável das ações sensíveis: equipe, convites, credenciais, integrações, telefonia, políticas de ligação, bloqueios e consentimentos. Gravado pelo próprio banco; ninguém edita nem apaga."
      />
      <Suspense fallback={<SkeletonRows rows={6} />}>
        <AuditList {...props} />
      </Suspense>
    </>
  );
}
