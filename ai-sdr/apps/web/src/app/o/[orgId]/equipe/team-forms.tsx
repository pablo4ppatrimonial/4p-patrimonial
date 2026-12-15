"use client";

import { useActionState, useEffect, useRef, useState, useTransition } from "react";

import { SubmitButton } from "@/components/submit-button";
import { ErrorNotice, Label, buttonClass, inputClass } from "@/components/ui";
import { ROLE_LABELS, type Role } from "@/lib/types";

import { type ActionResult, changeRole, inviteMember, removeMember, revokeInvitation } from "./actions";

const INVITABLE: Role[] = ["admin", "manager", "seller", "viewer"];

export function InviteForm({ orgId }: { orgId: string }) {
  const [state, action] = useActionState<ActionResult, FormData>(inviteMember.bind(null, orgId), {});
  const [copied, setCopied] = useState(false);

  return (
    <div className="space-y-4">
      <form action={action} className="grid gap-3 sm:grid-cols-[1fr_10rem_auto] sm:items-end">
        <div>
          <Label htmlFor="invite-email">E-mail</Label>
          <input id="invite-email" name="email" type="email" required className={inputClass} />
        </div>
        <div>
          <Label htmlFor="invite-role">Papel</Label>
          <select id="invite-role" name="role" defaultValue="seller" className={inputClass}>
            {INVITABLE.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABELS[r]}
              </option>
            ))}
          </select>
        </div>
        <SubmitButton pendingText="Convidando…">Convidar</SubmitButton>
      </form>
      {state.error && <ErrorNotice>{state.error}</ErrorNotice>}
      {state.acceptUrl && (
        <div className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm">
          <p className="text-emerald-200">
            Convite criado para <strong>{state.email}</strong>. Envie este link para a pessoa. Ele
            aparece só agora e vale uma vez:
          </p>
          <div className="mt-2 flex gap-2">
            <input readOnly value={state.acceptUrl} className={`${inputClass} font-mono text-xs`} aria-label="Link do convite" />
            <button
              type="button"
              className={buttonClass("secondary")}
              onClick={async () => {
                await navigator.clipboard.writeText(state.acceptUrl ?? "");
                setCopied(true);
              }}
            >
              {copied ? "Copiado" : "Copiar"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function RoleSelect({
  orgId,
  userId,
  role,
  allowed,
}: {
  orgId: string;
  userId: string;
  role: Role;
  allowed: Role[];
}) {
  const [state, action] = useActionState<ActionResult, FormData>(changeRole.bind(null, orgId, userId), {});
  const formRef = useRef<HTMLFormElement>(null);
  // Se a API recusar, o seletor volta para o papel atual.
  useEffect(() => {
    if (state.error) formRef.current?.reset();
  }, [state]);
  return (
    <form ref={formRef} action={action} className="flex items-center gap-2">
      <select
        name="role"
        defaultValue={role}
        aria-label="Papel"
        className={`${inputClass} w-36 py-1.5`}
        onChange={(e) => e.currentTarget.form?.requestSubmit()}
      >
        {allowed.map((r) => (
          <option key={r} value={r}>
            {ROLE_LABELS[r]}
          </option>
        ))}
      </select>
      {state.error && <span className="text-xs text-red-300">{state.error}</span>}
    </form>
  );
}

export function ConfirmButton({
  label,
  confirmText,
  onConfirm,
}: {
  label: string;
  confirmText: string;
  onConfirm: () => Promise<ActionResult>;
}) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string>();
  return (
    <span className="inline-flex items-center gap-2">
      <button
        type="button"
        disabled={pending}
        className={buttonClass("danger", "px-2.5 py-1 text-xs")}
        onClick={() => {
          if (!window.confirm(confirmText)) return;
          start(async () => setError((await onConfirm()).error));
        }}
      >
        {pending ? "…" : label}
      </button>
      {error && <span className="text-xs text-red-300">{error}</span>}
    </span>
  );
}

export function RemoveMemberButton({ orgId, userId, isSelf, name }: { orgId: string; userId: string; isSelf: boolean; name: string }) {
  return (
    <ConfirmButton
      label={isSelf ? "Sair" : "Remover"}
      confirmText={isSelf ? "Sair desta empresa?" : `Remover ${name} da empresa?`}
      onConfirm={() => removeMember(orgId, userId)}
    />
  );
}

export function RevokeInvitationButton({ orgId, invitationId, email }: { orgId: string; invitationId: string; email: string }) {
  return (
    <ConfirmButton
      label="Revogar"
      confirmText={`Revogar o convite de ${email}?`}
      onConfirm={() => revokeInvitation(orgId, invitationId)}
    />
  );
}
