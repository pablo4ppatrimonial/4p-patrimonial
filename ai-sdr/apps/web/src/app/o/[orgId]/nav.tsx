"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cx } from "@/components/ui";

const ITEMS = [
  { href: "", label: "Visão geral" },
  { href: "/leads", label: "Leads" },
  { href: "/campanhas", label: "Campanhas" },
  { href: "/ligacoes", label: "Ligações" },
  { href: "/agentes", label: "Agentes de IA" },
  { href: "/equipe", label: "Equipe" },
];

export function OrgNav({ orgId }: { orgId: string }) {
  const pathname = usePathname();
  const base = `/o/${orgId}`;
  return (
    <nav className="flex gap-1 overflow-x-auto md:flex-col" aria-label="Seções da empresa">
      {ITEMS.map((item) => {
        const href = base + item.href;
        const active = item.href === "" ? pathname === base : pathname.startsWith(href);
        return (
          <Link
            key={item.href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cx(
              "whitespace-nowrap rounded-lg px-3 py-2 text-sm transition",
              active
                ? "bg-indigo-500/15 text-indigo-100"
                : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100",
            )}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
