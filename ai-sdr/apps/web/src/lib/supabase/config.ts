/**
 * Endereço e chave pública do Supabase Auth. Lidos só no servidor (login por
 * Server Actions e proxy), então a mesma imagem Docker serve qualquer ambiente.
 * A chave é a pública ("anon"/"publishable"): não dá acesso a nenhum dado do
 * AI SDR, que fica no schema `sdr`, fechado para ela.
 */
export function supabaseConfig(): { url: string; key: string } {
  const url = process.env.SUPABASE_URL;
  const key = process.env.SUPABASE_ANON_KEY;
  if (!url || !key) {
    throw new Error("SUPABASE_URL e SUPABASE_ANON_KEY precisam estar definidas (veja docs/env.md)");
  }
  return { url: url.replace(/\/+$/, ""), key };
}
