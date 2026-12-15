import { Suspense } from "react";

import { AuthForm } from "../auth-form";

export const metadata = { title: "Criar conta · AI SDR" };

export default function SignUpPage() {
  return (
    <>
      <h1 className="mt-3 text-2xl font-semibold tracking-tight text-white">Criar conta</h1>
      <p className="mt-1 text-sm text-zinc-400">
        Depois do cadastro você cria sua empresa ou aceita um convite.
      </p>
      <Suspense>
        <AuthForm mode="signup" />
      </Suspense>
    </>
  );
}
