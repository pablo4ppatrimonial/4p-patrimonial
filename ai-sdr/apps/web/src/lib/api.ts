import "server-only";

export type CheckStatus = { status: "ok" | "error"; error?: string | null };
export type Readiness = { status: "ok" | "error"; checks: Record<string, CheckStatus> };

export type ReadinessResult =
  | { reachable: true; httpStatus: number; body: Readiness }
  | { reachable: false; error: string };

/** URL da API vista pelo servidor Next (rede interna do Docker em produção). */
export function apiInternalUrl(): string {
  const url = process.env.API_INTERNAL_URL;
  if (!url) {
    throw new Error("API_INTERNAL_URL não está definida (veja docs/env.md)");
  }
  return url.replace(/\/+$/, "");
}

export async function fetchReadiness(timeoutMs = 3000): Promise<ReadinessResult> {
  try {
    const res = await fetch(`${apiInternalUrl()}/health/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
    });
    const body = (await res.json()) as Readiness;
    return { reachable: true, httpStatus: res.status, body };
  } catch (err) {
    return { reachable: false, error: err instanceof Error ? err.message : String(err) };
  }
}
