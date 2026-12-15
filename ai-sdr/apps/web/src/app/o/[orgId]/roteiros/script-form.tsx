"use client";

import { useActionState, useState, useTransition } from "react";

import { SubmitButton } from "@/components/submit-button";
import { Card, ErrorNotice, Label, buttonClass, inputClass } from "@/components/ui";
import { SPIN_STAGES, SPIN_STAGE_HINTS, SPIN_STAGE_LABELS, type SpinScriptContent } from "@/lib/types";

import { type ScriptFormState, deleteScript, publishScript, saveScript } from "./actions";

const textareaClass = `${inputClass} min-h-24 font-[inherit] leading-relaxed`;

export function ScriptForm({
  orgId,
  mode,
  scriptId,
  initial,
}: {
  orgId: string;
  mode: "create" | "update" | "version";
  scriptId: string | null;
  initial: SpinScriptContent;
}) {
  const [state, action] = useActionState<ScriptFormState, FormData>(
    saveScript.bind(null, orgId, mode, scriptId),
    {},
  );
  // Depois de enviar, o React limpa o formulário: os campos voltam para o que foi enviado.
  const v = state.values ?? initial;
  const saved = mode === "update" && state.values && !state.error;

  return (
    <form action={action} className="space-y-6">
      <Card className="space-y-4 p-5">
        <div>
          <Label htmlFor="name">Nome do roteiro</Label>
          <input
            id="name"
            name="name"
            required
            maxLength={120}
            defaultValue={v.name}
            readOnly={mode !== "create"}
            className={inputClass}
          />
          {mode !== "create" && (
            <p className="mt-1 text-xs text-zinc-500">O nome é o mesmo em todas as versões.</p>
          )}
        </div>
        <div>
          <Label htmlFor="company_context">Empresa e oferta</Label>
          <textarea
            id="company_context"
            name="company_context"
            required
            maxLength={4000}
            defaultValue={v.company_context}
            placeholder="O que a empresa vende, para quem, e o que a ligação quer conseguir (ex.: agendar uma conversa com um consultor)."
            className={textareaClass}
          />
        </div>
        <div>
          <Label htmlFor="icp">Cliente ideal (opcional)</Label>
          <textarea id="icp" name="icp" maxLength={4000} defaultValue={v.icp ?? ""} className={textareaClass} />
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        {SPIN_STAGES.map((s) => (
          <Card key={s} className="space-y-3 p-5">
            <div>
              <h2 className="text-sm font-semibold text-zinc-100">{SPIN_STAGE_LABELS[s]}</h2>
              <p className="text-xs text-zinc-500">{SPIN_STAGE_HINTS[s]}</p>
            </div>
            <div>
              <Label htmlFor={`${s}.objectives`}>Objetivos (um por linha, pelo menos um)</Label>
              <textarea
                id={`${s}.objectives`}
                name={`${s}.objectives`}
                defaultValue={v.stages[s].objectives.join("\n")}
                className={textareaClass}
              />
            </div>
            <div>
              <Label htmlFor={`${s}.questions`}>Perguntas sugeridas (uma por linha)</Label>
              <textarea
                id={`${s}.questions`}
                name={`${s}.questions`}
                defaultValue={v.stages[s].questions.join("\n")}
                className={textareaClass}
              />
            </div>
          </Card>
        ))}
      </div>

      <Card className="space-y-4 p-5">
        <div>
          <Label htmlFor="objections">Objeções (uma por linha: objeção | como responder)</Label>
          <textarea
            id="objections"
            name="objections"
            defaultValue={v.objection_handlers.map((o) => `${o.objection} | ${o.response}`).join("\n")}
            placeholder="Está caro | Entender com o que está comparando e mostrar o custo de não resolver"
            className={textareaClass}
          />
        </div>
        <div>
          <Label htmlFor="forbidden_topics">Assuntos proibidos (um por linha)</Label>
          <textarea
            id="forbidden_topics"
            name="forbidden_topics"
            defaultValue={v.forbidden_topics.join("\n")}
            placeholder="Prometer resultado financeiro"
            className={textareaClass}
          />
        </div>
      </Card>

      {state.error && <ErrorNotice>{state.error}</ErrorNotice>}
      {saved && <p className="text-sm text-emerald-300">Rascunho salvo.</p>}
      <SubmitButton pendingText="Salvando…">
        {mode === "create" ? "Criar rascunho" : mode === "update" ? "Salvar rascunho" : "Salvar como nova versão"}
      </SubmitButton>
    </form>
  );
}

export function DraftActions({ orgId, scriptId }: { orgId: string; scriptId: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string>();
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        disabled={pending}
        className={buttonClass("primary")}
        onClick={() => {
          if (!window.confirm("Publicar esta versão? Ela passa a ser a usada nas ligações e não poderá mais ser alterada."))
            return;
          start(async () => setError((await publishScript(orgId, scriptId)).error));
        }}
      >
        Publicar
      </button>
      <button
        type="button"
        disabled={pending}
        className={buttonClass("danger")}
        onClick={() => {
          if (!window.confirm("Excluir este rascunho?")) return;
          start(async () => setError((await deleteScript(orgId, scriptId)).error));
        }}
      >
        Excluir rascunho
      </button>
      {error && <span className="text-sm text-red-300">{error}</span>}
    </div>
  );
}
