"use server";

import { refresh } from "next/cache";

import { ApiError, apiFetch } from "@/lib/api";
import type { InvitationCreated } from "@/lib/types";

// Cada ação chama a API com o token do usuário: a API confere de novo se ele é
// membro e se o papel dele permite a ação. Nada aqui confia no navegador.

export type ActionResult = { error?: string; acceptUrl?: string; email?: string };

async function run(fn: () => Promise<ActionResult | void>): Promise<ActionResult> {
  try {
    const result = (await fn()) ?? {};
    refresh();
    return result;
  } catch (err) {
    if (err instanceof ApiError) return { error: err.message };
    throw err;
  }
}

const enc = encodeURIComponent;

export async function inviteMember(
  orgId: string,
  _: ActionResult,
  formData: FormData,
): Promise<ActionResult> {
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  const role = String(formData.get("role") ?? "");
  return run(async () => {
    const inv = await apiFetch<InvitationCreated>(`/orgs/${enc(orgId)}/invitations`, {
      method: "POST",
      body: { email, role },
    });
    return { acceptUrl: inv.accept_url, email: inv.email };
  });
}

export async function changeRole(
  orgId: string,
  userId: string,
  _: ActionResult,
  formData: FormData,
): Promise<ActionResult> {
  return run(async () => {
    await apiFetch(`/orgs/${enc(orgId)}/members/${enc(userId)}`, {
      method: "PATCH",
      body: { role: String(formData.get("role") ?? "") },
    });
  });
}

export async function removeMember(orgId: string, userId: string): Promise<ActionResult> {
  return run(async () => {
    await apiFetch(`/orgs/${enc(orgId)}/members/${enc(userId)}`, { method: "DELETE" });
  });
}

export async function revokeInvitation(orgId: string, invitationId: string): Promise<ActionResult> {
  return run(async () => {
    await apiFetch(`/orgs/${enc(orgId)}/invitations/${enc(invitationId)}`, { method: "DELETE" });
  });
}
