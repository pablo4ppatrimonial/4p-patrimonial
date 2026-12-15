import { Suspense } from "react";

import { AuthForm } from "../auth-form";

export const metadata = { title: "Entrar · AI SDR" };

export default function LoginPage() {
  return (
    <>
      <h1 className="mt-3 text-2xl font-semibold tracking-tight text-white">Entrar</h1>
      <p className="mt-1 text-sm text-zinc-400">Acesse o painel da sua empresa.</p>
      <Suspense>
        <AuthForm mode="login" />
      </Suspense>
    </>
  );
}
