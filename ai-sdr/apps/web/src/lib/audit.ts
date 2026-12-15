/** Texto em português para cada linha da auditoria. */
import { ROLE_LABELS, type AuditEntry, type Role } from "./types";

const ENTITY: Record<string, string> = {
  organizations: "Empresa",
  memberships: "Membro",
  invitations: "Convite",
  subscriptions: "Assinatura",
  secrets: "Credencial",
  integrations: "Integração",
  telephony_accounts: "Conta de telefonia",
  phone_numbers: "Número de telefone",
  outbound_webhooks: "Webhook",
  calling_policies: "Política de ligação",
  suppression_list: "Bloqueio de número",
  lead_consents: "Consentimento (LGPD)",
};

const SPECIFIC: Record<string, string> = {
  "organizations.insert": "Empresa criada",
  "memberships.insert": "Pessoa entrou na empresa",
  "memberships.update": "Papel alterado",
  "memberships.delete": "Pessoa saiu ou foi removida",
  "invitations.insert": "Convite criado",
  "secrets.insert": "Credencial cadastrada",
  "secrets.update": "Credencial trocada ou recifrada",
  "secrets.delete": "Credencial removida",
  "suppression_list.insert": "Número bloqueado",
  "suppression_list.delete": "Bloqueio removido",
};

const VERB: Record<string, string> = { insert: "criado(a)", update: "alterado(a)", delete: "removido(a)" };

type Diff = {
  novo?: Record<string, unknown>;
  anterior?: Record<string, unknown>;
  alteracoes?: Record<string, { de: unknown; para: unknown } | string>;
};

function role(value: unknown): string {
  return ROLE_LABELS[value as Role] ?? String(value);
}

export function auditTitle(entry: AuditEntry): string {
  const diff = (entry.diff ?? {}) as Diff;
  if (entry.action === "invitations.update") {
    if (diff.alteracoes?.accepted_at) return "Convite aceito";
    if (diff.alteracoes?.revoked_at) return "Convite revogado";
  }
  if (SPECIFIC[entry.action]) return SPECIFIC[entry.action];
  const [table, op] = entry.action.split(".");
  return `${ENTITY[table] ?? table} ${VERB[op] ?? op}`;
}

/** Resumo de uma linha: o que mudou, sem precisar abrir o detalhe. */
export function auditSummary(entry: AuditEntry): string | null {
  const diff = (entry.diff ?? {}) as Diff;
  switch (entry.action) {
    case "memberships.insert":
      return `como ${role(diff.novo?.role)}`;
    case "memberships.update": {
      const change = diff.alteracoes?.role;
      return change && typeof change === "object" ? `de ${role(change.de)} para ${role(change.para)}` : null;
    }
    case "memberships.delete":
      return `era ${role(diff.anterior?.role)}`;
    case "invitations.insert":
      return `${String(diff.novo?.email ?? "")} como ${role(diff.novo?.role)}`;
    case "organizations.insert":
      return String(diff.novo?.name ?? "");
    case "secrets.insert":
    case "secrets.delete":
      return `tipo ${String((diff.novo ?? diff.anterior)?.kind ?? "")} · o valor nunca é registrado`;
    default:
      return null;
  }
}

export function actorLabel(entry: AuditEntry): string {
  if (entry.actor_type === "user") return entry.actor_name || entry.actor_email || "Usuário removido";
  return { system: "Sistema", ai: "Agente de IA", integration: "Integração" }[entry.actor_type];
}
