"use server";

import { ApiError, apiFetch } from "@/lib/api";

export type AcceptState = { error?: string; orgId?: string };

export async function acceptInvitation(_: AcceptState, formData: FormData): Promise<AcceptState> {
  const token = String(formData.get("token") ?? "");
  try {
    const { org_id: orgId } = await apiFetch<{ org_id: string; role: string }>("/invitations/accept", {
      method: "POST",
      body: { token },
    });
    return { orgId };
  } catch (err) {
    if (err instanceof ApiError) return { error: err.message };
    throw err;
  }
}
