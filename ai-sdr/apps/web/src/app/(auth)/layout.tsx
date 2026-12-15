import Link from "next/link";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <div className="w-full max-w-sm">
        <Link href="/login" className="text-xs font-semibold uppercase tracking-[0.25em] text-indigo-400">
          AI SDR
        </Link>
        {children}
      </div>
    </main>
  );
}
