import Link from "next/link";
import { Suspense } from "react";

import { Badge } from "@/components/ui";
import { UserMenu } from "@/components/user-menu";
import { getOrganization } from "@/lib/org";
import { MEMBER_MANAGERS, ROLE_LABELS } from "@/lib/types";

import { OrgNav } from "./nav";

async function OrgSwitcher({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const org = await getOrganization(orgId);
  return (
    <div className="min-w-0">
      <Link href="/empresas" className="text-[11px] uppercase tracking-[0.2em] text-zinc-500 hover:text-zinc-300">
        Trocar empresa
      </Link>
      <div className="mt-0.5 flex items-center gap-2">
        <p className="truncate text-sm font-semibold text-zinc-100">{org.name}</p>
        <Badge tone="indigo">{ROLE_LABELS[org.role]}</Badge>
      </div>
    </div>
  );
}

async function Sidebar({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const org = await getOrganization(orgId);
  return <OrgNav orgId={orgId} canManage={MEMBER_MANAGERS.includes(org.role)} />;
}

export default function OrgLayout({ children, params }: LayoutProps<"/o/[orgId]">) {
  return (
    <div className="flex flex-1 flex-col md:flex-row">
      <aside className="border-b border-white/5 p-4 md:w-60 md:shrink-0 md:border-b-0 md:border-r">
        <p className="mb-4 hidden px-3 text-xs font-semibold uppercase tracking-[0.25em] text-indigo-400 md:block">
          AI SDR
        </p>
        <Suspense fallback={<div className="h-40 animate-pulse rounded-lg bg-white/[0.03]" />}>
          <Sidebar params={params} />
        </Suspense>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-4 border-b border-white/5 px-6 py-3">
          <Suspense fallback={<div className="h-9 w-48 animate-pulse rounded bg-white/[0.04]" />}>
            <OrgSwitcher params={params} />
          </Suspense>
          <Suspense fallback={<div className="h-8 w-32 animate-pulse rounded bg-white/[0.04]" />}>
            <UserMenu />
          </Suspense>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 px-6 py-8">{children}</main>
      </div>
    </div>
  );
}
