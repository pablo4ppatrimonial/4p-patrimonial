import "server-only";

import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { createSupabaseServerClient } from "./supabase/server";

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

/** Erro devolvido pela API, com a mensagem pronta para mostrar ao usuário. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function detailMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return "Dados inválidos. Confira os campos e tente de novo.";
  return `Erro inesperado da API (HTTP ${status})`;
}

/**
 * Chamada à API em nome do usuário logado. O token vem da sessão do Supabase
 * (cookie renovado pelo proxy). A API confere o token e o papel em cada chamada.
 * Sem sessão, ou com sessão recusada pela API (401), manda para o login.
 */
export async function apiFetch<T>(
  path: string,
  init: { method?: string; body?: unknown } = {},
): Promise<T> {
  const supabase = await createSupabaseServerClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) redirect("/login");

  // Repassa o IP de quem acessou o painel (a auditoria registra o IP). A API
  // só aceita este cabeçalho vindo de proxies confiáveis (FORWARDED_ALLOW_IPS).
  const forwardedFor = (await headers()).get("x-forwarded-for");

  let res: Response;
  try {
    res = await fetch(`${apiInternalUrl()}${path}`, {
      method: init.method ?? "GET",
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${session.access_token}`,
        ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}),
        ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    throw new ApiError(503, "Não foi possível falar com a API. Tente de novo em instantes.");
  }

  if (res.status === 401) redirect("/login");
  if (res.status === 204) return undefined as T;
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, detailMessage(body, res.status));
  return body as T;
}
