import { connection } from "next/server";

import { fetchReadiness } from "@/lib/api";

const LABELS: Record<string, string> = {
  api: "API",
  database: "Banco de dados",
  redis: "Fila (Redis)",
};

function Row({ name, ok, detail }: { name: string; ok: boolean; detail?: string | null }) {
  return (
    <li className="flex items-center justify-between gap-4 py-3">
      <span className="text-sm text-zinc-300">{LABELS[name] ?? name}</span>
      <span className="flex items-center gap-2 text-sm">
        {detail ? <span className="font-mono text-xs text-zinc-500">{detail}</span> : null}
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
            ok ? "bg-emerald-500/10 text-emerald-400" : "bg-red-500/10 text-red-400"
          }`}
        >
          <span className={`size-1.5 rounded-full ${ok ? "bg-emerald-400" : "bg-red-400"}`} />
          {ok ? "Operacional" : "Indisponível"}
        </span>
      </span>
    </li>
  );
}

/** Mostra o estado real das dependências, consultado a cada requisição. */
export async function SystemStatus() {
  await connection();
  const result = await fetchReadiness();

  if (!result.reachable) {
    return (
      <ul className="divide-y divide-white/5">
        <Row name="api" ok={false} detail={result.error} />
      </ul>
    );
  }
  return (
    <ul className="divide-y divide-white/5">
      <Row name="api" ok />
      {Object.entries(result.body.checks).map(([name, check]) => (
        <Row key={name} name={name} ok={check.status === "ok"} detail={check.error} />
      ))}
    </ul>
  );
}

export function SystemStatusSkeleton() {
  return (
    <ul className="divide-y divide-white/5" aria-busy="true">
      {["api", "database", "redis"].map((name) => (
        <li key={name} className="flex items-center justify-between py-3">
          <span className="text-sm text-zinc-300">{LABELS[name]}</span>
          <span className="h-5 w-24 animate-pulse rounded-full bg-white/5" />
        </li>
      ))}
    </ul>
  );
}
