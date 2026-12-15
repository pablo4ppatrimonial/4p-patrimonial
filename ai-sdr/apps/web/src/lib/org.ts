import "server-only";

import { notFound } from "next/navigation";
import { cache } from "react";

import { ApiError, apiFetch } from "./api";
import type { Organization } from "./types";

/**
 * Empresa da rota; 404 se ela não existir ou o usuário não for membro.
 * `cache`: layout, menu e página pedem a mesma empresa numa só requisição à API.
 */
export const getOrganization = cache(async (orgId: string): Promise<Organization> => {
  try {
    return await apiFetch<Organization>(`/orgs/${encodeURIComponent(orgId)}`);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 422)) notFound();
    throw err;
  }
});
