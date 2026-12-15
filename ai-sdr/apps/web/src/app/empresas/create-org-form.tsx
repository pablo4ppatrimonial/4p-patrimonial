"use client";

import { useActionState, useState } from "react";

import { SubmitButton } from "@/components/submit-button";
import { ErrorNotice, Label, inputClass } from "@/components/ui";

import { type CreateOrgState, createOrganization } from "./actions";

function toSlug(name: string): string {
  return name
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 50);
}

export function CreateOrgForm() {
  const [state, action] = useActionState<CreateOrgState, FormData>(createOrganization, {});
  const [name, setName] = useState(state.name ?? "");
  const [slug, setSlug] = useState(state.slug ?? "");
  const [slugEdited, setSlugEdited] = useState(Boolean(state.slug));

  return (
    <form action={action} className="space-y-4">
      <div>
        <Label htmlFor="org-name">Nome da empresa</Label>
        <input
          id="org-name"
          name="name"
          required
          minLength={2}
          maxLength={120}
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (!slugEdited) setSlug(toSlug(e.target.value));
          }}
          className={inputClass}
        />
      </div>
      <div>
        <Label htmlFor="org-slug">Endereço (identificador único)</Label>
        <input
          id="org-slug"
          name="slug"
          required
          pattern="[a-z0-9]([a-z0-9\-]{1,48}[a-z0-9])?"
          title="Letras minúsculas, números e hífen (3 a 50 caracteres)"
          value={slug}
          onChange={(e) => {
            setSlugEdited(true);
            setSlug(e.target.value.toLowerCase());
          }}
          className={inputClass}
        />
        <p className="mt-1 text-xs text-zinc-600">Letras minúsculas, números e hífen.</p>
      </div>
      {state.error && <ErrorNotice>{state.error}</ErrorNotice>}
      <SubmitButton pendingText="Criando…">Criar empresa</SubmitButton>
    </form>
  );
}
