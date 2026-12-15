import { Suspense } from "react";

import { Card } from "@/components/ui";
import { createSupabaseServerClient } from "@/lib/supabase/server";

import { AcceptInvite } from "./accept-invite";

export const metadata = { title: "Aceitar convite · AI SDR" };

async function SessionAwareAccept() {
  const supabase = await createSupabaseServerClient();
  const { data } = await supabase.auth.getClaims();
  const email = typeof data?.claims?.email === "string" ? data.claims.email : null;
  return <AcceptInvite email={email} />;
}

export default function AcceptInvitePage() {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <div className="w-full max-w-md">
        <p className="text-xs font-semibold uppercase tracking-[0.25em] text-indigo-400">AI SDR</p>
        <h1 className="mt-3 text-2xl font-semibold tracking-tight text-white">Convite para equipe</h1>
        <Card className="mt-6 p-6">
          <Suspense fallback={<p className="text-sm text-zinc-500">Carregando…</p>}>
            <SessionAwareAccept />
          </Suspense>
        </Card>
      </div>
    </main>
  );
}
