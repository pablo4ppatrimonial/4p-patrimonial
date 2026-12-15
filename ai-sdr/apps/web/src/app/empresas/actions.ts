"use server";

import { redirect } from "next/navigation";

import { ApiError, apiFetch } from "@/lib/api";
import type { Organization } from "@/lib/types";

export type CreateOrgState = { error?: string; name?: string; slug?: string };

export async function createOrganization(
  _: CreateOrgState,
  formData: FormData,
): Promise<CreateOrgState> {
  const name = String(formData.get("name") ?? "").trim();
  const slug = String(formData.get("slug") ?? "").trim().toLowerCase();
  let org: Organization;
  try {
    org = await apiFetch<Organization>("/orgs", { method: "POST", body: { name, slug } });
  } catch (err) {
    if (err instanceof ApiError) return { error: err.message, name, slug };
    throw err;
  }
  redirect(`/o/${org.id}`);
}
