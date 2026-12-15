"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useActionState } from "react";

import { SubmitButton } from "@/components/submit-button";
import { Card, ErrorNotice, Label, inputClass } from "@/components/ui";

import { type AuthFormState, signIn, signUp } from "./actions";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const searchParams = useSearchParams();
  const next = searchParams.get("next") ?? "";
  const confirmFailed = searchParams.get("erro") === "confirmacao";
  const [state, action] = useActionState<AuthFormState, FormData>(
    mode === "login" ? signIn : signUp,
    {},
  );
  const otherHref = `${mode === "login" ? "/cadastro" : "/login"}${next ? `?next=${encodeURIComponent(next)}` : ""}`;

  if (state.info) {
    return (
      <Card className="mt-6 p-6">
        <p className="text-sm text-zinc-200">{state.info}</p>
        <Link href={otherHref} className="mt-4 inline-block text-sm text-indigo-300 hover:text-indigo-200">
          Voltar para o login
        </Link>
      </Card>
    );
  }

  return (
    <Card className="mt-6 p-6">
      <form action={action} className="space-y-4">
        <input type="hidden" name="next" value={next} />
        {mode === "signup" && (
          <div>
            <Label htmlFor="full_name">Nome completo</Label>
            <input id="full_name" name="full_name" autoComplete="name" required className={inputClass} />
          </div>
        )}
        <div>
          <Label htmlFor="email">E-mail</Label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            required
            defaultValue={state.email}
            className={inputClass}
          />
        </div>
        <div>
          <Label htmlFor="password">Senha</Label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            minLength={mode === "signup" ? 8 : undefined}
            required
            className={inputClass}
          />
        </div>
        {state.error && <ErrorNotice>{state.error}</ErrorNotice>}
        {!state.error && confirmFailed && (
          <ErrorNotice>O link de confirmação é inválido ou venceu. Entre ou cadastre-se de novo.</ErrorNotice>
        )}
        <SubmitButton className="w-full" pendingText={mode === "login" ? "Entrando…" : "Criando conta…"}>
          {mode === "login" ? "Entrar" : "Criar conta"}
        </SubmitButton>
      </form>
      <p className="mt-5 text-center text-sm text-zinc-500">
        {mode === "login" ? "Ainda não tem conta? " : "Já tem conta? "}
        <Link href={otherHref} className="text-indigo-300 hover:text-indigo-200">
          {mode === "login" ? "Cadastre-se" : "Entrar"}
        </Link>
      </p>
    </Card>
  );
}
