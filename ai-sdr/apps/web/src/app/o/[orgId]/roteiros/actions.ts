"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";

import { ApiError, apiFetch } from "@/lib/api";
import { SPIN_STAGES, type SpinScript, type SpinScriptContent } from "@/lib/types";

// A API valida o conteúdo (sdr_core.spin) e confere o papel em cada chamada.

export type ScriptFormState = { error?: string; values?: SpinScriptContent };

const enc = encodeURIComponent;

function lines(value: FormDataEntryValue | null): string[] {
  return String(value ?? "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
}

/** Uma objeção por linha, no formato "objeção | resposta". */
function objections(value: FormDataEntryValue | null): { objection: string; response: string }[] {
  return lines(value).map((line) => {
    const at = line.indexOf("|");
    return at < 0
      ? { objection: line, response: "" }
      : { objection: line.slice(0, at).trim(), response: line.slice(at + 1).trim() };
  });
}

function parse(formData: FormData): SpinScriptContent {
  const stages = Object.fromEntries(
    SPIN_STAGES.map((s) => [
      s,
      { objectives: lines(formData.get(`${s}.objectives`)), questions: lines(formData.get(`${s}.questions`)) },
    ]),
  ) as SpinScriptContent["stages"];
  const icp = String(formData.get("icp") ?? "").trim();
  return {
    name: String(formData.get("name") ?? "").trim(),
    company_context: String(formData.get("company_context") ?? "").trim(),
    icp: icp || null,
    stages,
    objection_handlers: objections(formData.get("objections")),
    forbidden_topics: lines(formData.get("forbidden_topics")),
  };
}

/**
 * Salva o formulário. `mode`:
 *  - create: roteiro novo (versão 1, rascunho)
 *  - update: altera o rascunho `scriptId`
 *  - version: nova versão (rascunho) a partir de `scriptId`
 */
export async function saveScript(
  orgId: string,
  mode: "create" | "update" | "version",
  scriptId: string | null,
  _: ScriptFormState,
  formData: FormData,
): Promise<ScriptFormState> {
  const values = parse(formData);
  const base = `/orgs/${enc(orgId)}/spin-scripts`;
  let saved: SpinScript;
  try {
    if (mode === "create") {
      saved = await apiFetch<SpinScript>(base, { method: "POST", body: values });
    } else if (mode === "update") {
      saved = await apiFetch<SpinScript>(`${base}/${enc(scriptId ?? "")}`, { method: "PUT", body: values });
    } else {
      saved = await apiFetch<SpinScript>(`${base}/${enc(scriptId ?? "")}/versions`, {
        method: "POST",
        body: values,
      });
    }
  } catch (err) {
    if (err instanceof ApiError) return { error: err.message, values };
    throw err;
  }
  if (mode === "update") {
    refresh();
    return { values };
  }
  redirect(`/o/${enc(orgId)}/roteiros/${enc(saved.id)}`);
}

export async function publishScript(orgId: string, scriptId: string): Promise<{ error?: string }> {
  try {
    await apiFetch(`/orgs/${enc(orgId)}/spin-scripts/${enc(scriptId)}/publish`, { method: "POST" });
  } catch (err) {
    if (err instanceof ApiError) return { error: err.message };
    throw err;
  }
  refresh();
  return {};
}

export async function deleteScript(orgId: string, scriptId: string): Promise<{ error?: string }> {
  try {
    await apiFetch(`/orgs/${enc(orgId)}/spin-scripts/${enc(scriptId)}`, { method: "DELETE" });
  } catch (err) {
    if (err instanceof ApiError) return { error: err.message };
    throw err;
  }
  redirect(`/o/${enc(orgId)}/roteiros`);
}
