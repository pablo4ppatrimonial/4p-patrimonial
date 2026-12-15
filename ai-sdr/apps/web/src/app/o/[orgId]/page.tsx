import Link from "next/link";
import { Suspense } from "react";

import { Card, PageHeader, cx } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { Summary } from "@/lib/types";

export const metadata = { title: "Visão geral · AI SDR" };

function Stat({ label, value, href }: { label: string; value: number | string; href: string }) {
  return (
    <Link href={href} className="block">
      <Card className="p-5 transition hover:border-white/20">
        <p className="text-xs uppercase tracking-wider text-zinc-500">{label}</p>
        <p className="mt-2 font-mono text-3xl font-semibold tabular-nums text-white">{value}</p>
      </Card>
    </Link>
  );
}

function Step({ done, children }: { done: boolean; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-3 py-2.5 text-sm">
      <span
        aria-hidden
        className={cx(
          "mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border text-[11px]",
          done ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-300" : "border-white/15 text-zinc-600",
        )}
      >
        {done ? "✓" : ""}
      </span>
      <span className={done ? "text-zinc-500 line-through" : "text-zinc-300"}>{children}</span>
      <span className="sr-only">{done ? "(feito)" : "(pendente)"}</span>
    </li>
  );
}

async function Overview({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const s = await apiFetch<Summary>(`/orgs/${orgId}/summary`);
  const base = `/o/${orgId}`;
  return (
    <>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Leads" value={s.leads} href={`${base}/leads`} />
        <Stat label="Ligações" value={s.calls} href={`${base}/ligacoes`} />
        <Stat label="Agentes de IA" value={s.agents} href={`${base}/agentes`} />
        <Stat label="Pessoas na equipe" value={s.members} href={`${base}/equipe`} />
      </div>
      <Card className="p-5">
        <h2 className="text-sm font-semibold text-zinc-100">Primeiros passos</h2>
        <p className="mt-1 text-xs text-zinc-500">
          Os indicadores de desempenho (taxa de atendimento, leads quentes, custo por lead) chegam
          na Fase 4. Por enquanto, o painel mostra o que já existe no banco.
        </p>
        <ul className="mt-3 divide-y divide-white/5">
          <Step done>Criar a empresa</Step>
          <Step done={s.members > 1 || (s.pending_invitations ?? 0) > 0}>
            <Link href={`${base}/equipe`} className="hover:text-white">
              Convidar a equipe
            </Link>
          </Step>
          <Step done={s.agents > 0}>Configurar o primeiro agente de IA (Fase 2)</Step>
          <Step done={s.campaigns > 0}>Conectar uma origem de leads (Fase 5)</Step>
          <Step done={s.calls > 0}>Fazer a primeira ligação (Fase 2)</Step>
        </ul>
      </Card>
    </>
  );
}

export default function OverviewPage({ params }: PageProps<"/o/[orgId]">) {
  return (
    <>
      <PageHeader title="Visão geral" description="Resumo da operação desta empresa." />
      <Suspense
        fallback={
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <div key={i} className="h-28 animate-pulse rounded-2xl bg-white/[0.03]" />
            ))}
          </div>
        }
      >
        <Overview params={params} />
      </Suspense>
    </>
  );
}
