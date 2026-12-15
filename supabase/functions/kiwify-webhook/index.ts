import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

// SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY são injetadas automaticamente pelo
// Supabase em toda Edge Function. Nunca coloque chaves no código.
const SUPABASE_URL = Deno.env.get("SUPABASE_URL");
const SUPABASE_SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
if (!SUPABASE_URL || !SUPABASE_SERVICE_ROLE_KEY) {
  throw new Error("SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY precisam estar definidas");
}
const LOWTICKET_PRODUCT_ID = "60541fc0-3def-11f1-ab4b-95e1193d73e9";
const RESEND_API_KEY = Deno.env.get("RESEND_API_KEY") ?? "";

const supabase = createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
  auth: { autoRefreshToken: false, persistSession: false },
});

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") {
    return new Response("Method Not Allowed", { status: 405 });
  }

  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }

  const orderStatus = body["order_status"] as string | undefined;
  const customer = body["Customer"] as Record<string, string> | undefined;
  const email = customer?.["email"];

  // --- REEMBOLSO: bloqueia acesso do aluno ---
  if (orderStatus === "refunded") {
    if (!email) {
      return new Response(JSON.stringify({ error: "Missing customer email" }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      });
    }

    const { error: updateError } = await supabase
      .from("profiles")
      .update({ status: "inativo" })
      .eq("email", email);

    if (updateError) {
      return new Response(JSON.stringify({ error: updateError.message }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      });
    }

    return new Response(
      JSON.stringify({ success: true, action: "deactivated", email }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  }

  if (orderStatus !== "paid") {
    return new Response(JSON.stringify({ ignored: true, order_status: orderStatus }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }

  const name = customer?.["name"] ?? "";

  if (!email) {
    return new Response(JSON.stringify({ error: "Missing customer email" }), {
      status: 422,
      headers: { "Content-Type": "application/json" },
    });
  }

  // 1. Gera link via admin sem enviar e-mail pelo Supabase.
  //    "invite" cria o usuário se não existir; se já existir, usa "magiclink".
  //    Ambos os tipos fazem auth.html exibir o formulário "Criar senha".
  let { data: linkData, error: linkError } = await supabase.auth.admin.generateLink({
    type: "invite",
    email,
    options: { redirectTo: "https://4ppatrimonial.com.br" },
  });

  if (linkError?.message?.includes("already been registered")) {
    ({ data: linkData, error: linkError } = await supabase.auth.admin.generateLink({
      type: "magiclink",
      email,
      options: { redirectTo: "https://4ppatrimonial.com.br" },
    }));
  }

  if (linkError) {
    return new Response(JSON.stringify({ error: linkError.message }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }

  const actionLink = linkData.properties?.action_link;
  const userId = linkData.user.id;

  // 2. Upsert do perfil
  const { error: profileError } = await supabase.from("profiles").upsert(
    { id: userId, email, nome: name, plano: "lowticket", status: "ativo" },
    { onConflict: "id" }
  );

  if (profileError) {
    return new Response(JSON.stringify({ error: profileError.message }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }

  // 3. Envia e-mail de boas-vindas via Resend (sem depender do e-mail do Supabase)
  const firstName = name.split(" ")[0] || "aluno(a)";

  const emailRes = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${RESEND_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      from: "4P Patrimonial <contato@4ppatrimonial.com.br>",
      to: [email],
      subject: "Seu acesso ao 4P Patrimonial está pronto!",
      html: `
        <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:24px;color:#1a1a1a;">
          <h2>Olá, ${firstName}!</h2>
          <p>Seu acesso à plataforma <strong>4P Patrimonial</strong> está pronto.</p>
          <p>Clique no botão abaixo para criar sua senha e começar a acessar o conteúdo:</p>
          <div style="text-align:center;margin:32px 0;">
            <a href="${actionLink}"
              style="background-color:#2563eb;color:#fff;padding:14px 28px;text-decoration:none;border-radius:6px;font-size:16px;font-weight:bold;display:inline-block;">
              Criar minha senha e acessar
            </a>
          </div>
          <p style="color:#555;">
            Após criar sua senha, você poderá entrar a qualquer momento em
            <a href="https://4ppatrimonial.com.br">4ppatrimonial.com.br</a>.
          </p>
          <div style="background:#fffbeb;border:1px solid #fcd34d;border-radius:8px;padding:14px 18px;margin:20px 0;">
            <p style="margin:0 0 8px 0;color:#92400e;font-weight:bold;">📬 Não encontrou este e-mail?</p>
            <p style="margin:0;color:#78350f;font-size:14px;">
              Verifique também a sua <strong>caixa de spam</strong> ou lixo eletrônico —
              às vezes ele pode cair por lá.
            </p>
          </div>
          <div style="background:#f0fdf4;border:1px solid #86efac;border-radius:8px;padding:14px 18px;margin:20px 0;">
            <p style="margin:0 0 8px 0;color:#166534;font-weight:bold;">🔑 O link não funcionou?</p>
            <p style="margin:0;color:#15803d;font-size:14px;">
              Sem problema! Acesse <a href="https://4ppatrimonial.com.br" style="color:#15803d;font-weight:bold;">4ppatrimonial.com.br</a>,
              clique em <strong>"Recuperar senha"</strong> e informe o mesmo e-mail
              que você usou na compra (<strong>${email}</strong>).
              Você receberá um novo link para criar sua senha.
            </p>
          </div>
          <p style="color:#555;">Se você não reconhece esta compra, ignore este e-mail.</p>
          <hr style="border:none;border-top:1px solid #eee;margin:24px 0;" />
          <p style="color:#999;font-size:12px;">4P Patrimonial — Método de investimento patrimonial</p>
        </div>
      `,
    }),
  });

  if (!emailRes.ok) {
    const errText = await emailRes.text();
    return new Response(JSON.stringify({ error: `Email send failed: ${errText}` }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }

  return new Response(
    JSON.stringify({ success: true, user_id: userId, email }),
    { status: 200, headers: { "Content-Type": "application/json" } }
  );
});
