import "server-only";

import { notFound } from "next/navigation";

import { ApiError, apiFetch } from "./api";
import type { Organization } from "./types";

/** Empresa da rota; 404 se ela não existir ou o usuário não for membro. */
export async function getOrganization(orgId: string): Promise<Organization> {
  try {
    return await apiFetch<Organization>(`/orgs/${encodeURIComponent(orgId)}`);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 422)) notFound();
    throw err;
  }
}
