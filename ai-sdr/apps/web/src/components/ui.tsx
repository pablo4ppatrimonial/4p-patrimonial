import type { ComponentProps, ReactNode } from "react";

export function cx(...classes: (string | false | null | undefined)[]): string {
  return classes.filter(Boolean).join(" ");
}

export const inputClass =
  "w-full rounded-lg border border-white/10 bg-zinc-950/60 px-3 py-2 text-sm text-zinc-100 " +
  "placeholder:text-zinc-600 outline-none transition focus:border-indigo-400/60 " +
  "focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-50";

const buttonVariants = {
  primary:
    "bg-indigo-500 text-white shadow-lg shadow-indigo-500/20 hover:bg-indigo-400 " +
    "focus-visible:ring-indigo-400/50",
  secondary:
    "border border-white/10 bg-white/[0.04] text-zinc-200 hover:bg-white/[0.08] " +
    "focus-visible:ring-white/20",
  danger:
    "border border-red-500/30 bg-red-500/10 text-red-300 hover:bg-red-500/20 " +
    "focus-visible:ring-red-400/40",
  ghost: "text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-100 focus-visible:ring-white/20",
} as const;

export type ButtonVariant = keyof typeof buttonVariants;

export function buttonClass(variant: ButtonVariant = "primary", extra?: string): string {
  return cx(
    "inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium",
    "transition outline-none focus-visible:ring-2 disabled:cursor-not-allowed disabled:opacity-50",
    buttonVariants[variant],
    extra,
  );
}

export function Label({ children, ...props }: ComponentProps<"label">) {
  return (
    <label className="mb-1.5 block text-xs font-medium text-zinc-400" {...props}>
      {children}
    </label>
  );
}

export function Card({ className, ...props }: ComponentProps<"section">) {
  return (
    <section
      className={cx(
        "rounded-2xl border border-white/10 bg-white/[0.02] shadow-2xl shadow-black/30",
        className,
      )}
      {...props}
    />
  );
}

const badgeTones = {
  neutral: "border-white/10 bg-white/[0.04] text-zinc-300",
  indigo: "border-indigo-400/30 bg-indigo-500/10 text-indigo-200",
  green: "border-emerald-400/30 bg-emerald-500/10 text-emerald-300",
  amber: "border-amber-400/30 bg-amber-500/10 text-amber-200",
  red: "border-red-400/30 bg-red-500/10 text-red-300",
} as const;

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: keyof typeof badgeTones;
  children: ReactNode;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium",
        badgeTones[tone],
      )}
    >
      {children}
    </span>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-white">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-zinc-400">{description}</p>}
      </div>
      {actions}
    </header>
  );
}

export function EmptyState({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-white/10 px-6 py-16 text-center">
      <div className="mb-4 grid size-10 place-items-center rounded-full border border-white/10 bg-white/[0.03] text-zinc-500">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" className="size-5" aria-hidden>
          <path d="M3 7h18M3 12h18M3 17h10" strokeLinecap="round" />
        </svg>
      </div>
      <p className="text-sm font-medium text-zinc-200">{title}</p>
      <div className="mt-1 max-w-md text-sm text-zinc-500">{children}</div>
    </div>
  );
}

export function ErrorNotice({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-200">
      {children}
    </p>
  );
}

export function SkeletonRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-10 animate-pulse rounded-lg bg-white/[0.04]" />
      ))}
    </div>
  );
}

export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "America/Sao_Paulo",
  }).format(new Date(iso));
}
