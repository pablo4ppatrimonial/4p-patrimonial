"use server";

import { redirect } from "next/navigation";

import { createSupabaseServerClient } from "@/lib/supabase/server";

export type AuthFormState = { error?: string; info?: string; email?: string };

/** Só aceita destinos internos ("/..."), nunca "//outro-site" nem URLs completas. */
function safeNext(value: FormDataEntryValue | null): string {
  const next = typeof value === "string" ? value : "";
  return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\")
    ? next
    : "/empresas";
}

const AUTH_ERRORS: Record<string, string> = {
  invalid_credentials: "E-mail ou senha incorretos.",
  email_not_confirmed: "Confirme seu e-mail antes de entrar. Veja a mensagem que enviamos.",
  user_already_exists: "Já existe uma conta com este e-mail. Entre com sua senha.",
  weak_password: "Senha fraca. Use pelo menos 8 caracteres, misturando letras e números.",
  over_request_rate_limit: "Muitas tentativas. Aguarde alguns minutos e tente de novo.",
  over_email_send_rate_limit: "Muitos e-mails enviados. Aguarde alguns minutos.",
};

function authErrorMessage(error: { code?: string; message: string }): string {
  return (error.code && AUTH_ERRORS[error.code]) || "Não foi possível concluir. Tente de novo.";
}

export async function signIn(_: AuthFormState, formData: FormData): Promise<AuthFormState> {
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  const password = String(formData.get("password") ?? "");
  if (!email || !password) return { error: "Informe e-mail e senha.", email };

  const supabase = await createSupabaseServerClient();
  const { error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) return { error: authErrorMessage(error), email };
  redirect(safeNext(formData.get("next")));
}

export async function signUp(_: AuthFormState, formData: FormData): Promise<AuthFormState> {
  const fullName = String(formData.get("full_name") ?? "").trim();
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  const password = String(formData.get("password") ?? "");
  if (fullName.length < 2) return { error: "Informe seu nome.", email };
  if (!email) return { error: "Informe seu e-mail.", email };
  if (password.length < 8) return { error: "A senha precisa ter pelo menos 8 caracteres.", email };

  const next = safeNext(formData.get("next"));
  const appUrl = (process.env.APP_PUBLIC_URL ?? "http://localhost:3000").replace(/\/+$/, "");
  const supabase = await createSupabaseServerClient();
  const { data, error } = await supabase.auth.signUp({
    email,
    password,
    options: {
      data: { full_name: fullName },
      emailRedirectTo: `${appUrl}/auth/confirm?next=${encodeURIComponent(next)}`,
    },
  });
  if (error) return { error: authErrorMessage(error), email };
  // Sem sessão: o projeto exige confirmação de e-mail antes do primeiro login.
  if (!data.session) {
    return { info: `Enviamos um link de confirmação para ${email}. Abra-o para ativar a conta.` };
  }
  redirect(next);
}

export async function signOut(): Promise<void> {
  const supabase = await createSupabaseServerClient();
  await supabase.auth.signOut();
  redirect("/login");
}
