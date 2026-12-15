// Edge Function admin-users
//
// Faz no servidor as operações de Supabase Auth que precisam da service_role:
// criar usuário, gerar link de acesso e bloquear/desbloquear. Só atende quem
// enviar um token de sessão válido de um usuário cadastrado em admin_users.
//
// SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY são injetadas pelo Supabase.
// SITE_URL (opcional) define para onde o link de acesso leva o aluno.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const SUPABASE_URL = Deno.env.get("SUPABASE_URL");
const SUPABASE_SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
if (!SUPABASE_URL || !SUPABASE_SERVICE_ROLE_KEY) {
  throw new Error("SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY precisam estar definidas");
}
const SITE_URL = (Deno.env.get("SITE_URL") ?? "https://4p-patrimonial.vercel.app").replace(/\/+$/, "");

const admin = createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
  auth: { autoRefreshToken: false, persistSession: false },
});

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// Destinos permitidos para o link de acesso; nunca aceitar URL livre do cliente.
const REDIRECT_PATHS = new Set(["/plataforma", "/mentoria"]);

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
  });
}

async function requireAdmin(req: Request): Promise<string | Response> {
  const token = req.headers.get("Authorization")?.replace(/^Bearer\s+/i, "");
  if (!token) return json(401, { error: "Faça login para continuar" });

  const { data, error } = await admin.auth.getUser(token);
  if (error || !data.user) return json(401, { error: "Sessão inválida ou expirada" });

  const { data: row, error: adminError } = await admin
    .from("admin_users")
    .select("user_id")
    .eq("user_id", data.user.id)
    .maybeSingle();
  if (adminError) {
    console.error("admin_users lookup failed", adminError.message);
    return json(500, { error: "Erro ao verificar permissão" });
  }
  if (!row) return json(403, { error: "Usuário sem permissão de administrador" });
  return data.user.id;
}

async function createUser(body: Record<string, unknown>): Promise<Response> {
  const email = String(body.email ?? "").trim().toLowerCase();
  const nome = body.nome == null ? null : String(body.nome).trim() || null;
  if (!EMAIL_RE.test(email)) return json(422, { error: "E-mail inválido" });

  const { data, error } = await admin.auth.admin.createUser({
    email,
    email_confirm: true,
    user_metadata: nome ? { nome } : {},
  });
  if (error || !data.user) return json(400, { error: error?.message ?? "Erro ao criar usuário" });
  return json(200, { user_id: data.user.id });
}

async function magicLink(body: Record<string, unknown>): Promise<Response> {
  const email = String(body.email ?? "").trim().toLowerCase();
  const path = String(body.redirect_path ?? "/plataforma");
  if (!EMAIL_RE.test(email)) return json(422, { error: "E-mail inválido" });
  if (!REDIRECT_PATHS.has(path)) return json(422, { error: "Destino do link não permitido" });

  const { data, error } = await admin.auth.admin.generateLink({
    type: "magiclink",
    email,
    options: { redirectTo: SITE_URL + path },
  });
  if (error) return json(400, { error: error.message });
  return json(200, { action_link: data.properties?.action_link ?? null });
}

async function setBanned(body: Record<string, unknown>): Promise<Response> {
  const userId = String(body.user_id ?? "");
  if (!UUID_RE.test(userId)) return json(422, { error: "user_id inválido" });
  if (typeof body.banned !== "boolean") return json(422, { error: "banned deve ser true ou false" });

  const { error } = await admin.auth.admin.updateUserById(userId, {
    ban_duration: body.banned ? "876600h" : "none",
  });
  if (error) return json(400, { error: error.message });
  return json(200, { ok: true });
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS_HEADERS });
  if (req.method !== "POST") return json(405, { error: "Método não permitido" });

  const adminId = await requireAdmin(req);
  if (adminId instanceof Response) return adminId;

  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return json(400, { error: "JSON inválido" });
  }

  const action = body.action;
  console.log(JSON.stringify({ event: "admin_action", action, admin_id: adminId }));
  switch (action) {
    case "create_user":
      return await createUser(body);
    case "magic_link":
      return await magicLink(body);
    case "set_banned":
      return await setBanned(body);
    default:
      return json(400, { error: "Ação desconhecida" });
  }
});
