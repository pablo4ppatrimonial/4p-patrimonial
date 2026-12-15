import { redirect } from "next/navigation";

// O proxy (src/proxy.ts) já manda "/" para /empresas ou /login conforme a sessão.
export default function Home() {
  redirect("/login");
}
