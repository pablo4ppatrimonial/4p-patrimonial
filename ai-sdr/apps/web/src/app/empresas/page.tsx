import Link from "next/link";
import { Suspense } from "react";

import { UserMenu } from "@/components/user-menu";
import { Badge, Card, SkeletonRows } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { type Me, ROLE_LABELS } from "@/lib/types";

import { CreateOrgForm } from "./create-org-form";

export const metadata = { title: "Empresas · AI SDR" };

async function OrganizationList() {
  const me = await apiFetch<Me>("/me");
  if (me.organizations.length === 0) {
    return (
      <p className="px-5 py-6 text-sm text-zinc-400">
        Você ainda não participa de nenhuma empresa. Crie a sua ao lado ou abra o link de um
        convite recebido.
      </p>
    );
  }
  return (
    <ul className="divide-y divide-white/5">
      {me.organizations.map((org) => (
        <li key={org.id}>
          <Link
            href={`/o/${org.id}`}
            className="flex items-center justify-between gap-4 px-5 py-4 transition hover:bg-white/[0.03]"
          >
            <div>
              <p className="text-sm font-medium text-zinc-100">{org.name}</p>
              <p className="text-xs text-zinc-500">{org.slug}</p>
            </div>
            <div className="flex items-center gap-2">
              {org.status !== "active" && <Badge tone="amber">{org.status}</Badge>}
              <Badge tone="indigo">{ROLE_LABELS[org.role]}</Badge>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function OrganizationsPage() {
  return (
    <div className="flex flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-white/5 px-6 py-4">
        <span className="text-xs font-semibold uppercase tracking-[0.25em] text-indigo-400">AI SDR</span>
        <Suspense fallback={<div className="h-8 w-32 animate-pulse rounded bg-white/[0.04]" />}>
          <UserMenu />
        </Suspense>
      </header>
      <main className="mx-auto grid w-full max-w-5xl flex-1 gap-6 px-6 py-10 md:grid-cols-[1fr_22rem]">
        <section>
          <h1 className="text-xl font-semibold tracking-tight text-white">Suas empresas</h1>
          <p className="mt-1 text-sm text-zinc-400">Escolha em qual empresa você quer trabalhar.</p>
          <Card className="mt-6 overflow-hidden">
            <Suspense fallback={<div className="p-5"><SkeletonRows /></div>}>
              <OrganizationList />
            </Suspense>
          </Card>
        </section>
        <aside>
          <Card className="p-5">
            <h2 className="text-sm font-semibold text-zinc-100">Nova empresa</h2>
            <p className="mb-4 mt-1 text-xs text-zinc-500">Você será o proprietário.</p>
            <CreateOrgForm />
          </Card>
        </aside>
      </main>
    </div>
  );
}
