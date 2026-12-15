import { Suspense } from "react";

import { SystemStatus, SystemStatusSkeleton } from "./system-status";

export const metadata = { title: "Status do sistema · AI SDR" };

export default function StatusPage() {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <div className="w-full max-w-md">
        <p className="text-xs font-medium uppercase tracking-[0.2em] text-indigo-400">AI SDR</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-white">Status do sistema</h1>
        <p className="mt-2 text-sm text-zinc-400">
          Consulta em tempo real das dependências da plataforma.
        </p>
        <section className="mt-8 rounded-2xl border border-white/10 bg-white/[0.02] px-5 py-2 shadow-2xl shadow-black/40">
          <Suspense fallback={<SystemStatusSkeleton />}>
            <SystemStatus />
          </Suspense>
        </section>
      </div>
    </main>
  );
}
