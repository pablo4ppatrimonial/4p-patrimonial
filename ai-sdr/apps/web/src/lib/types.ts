/** Formatos devolvidos pela API (services/api). */

export type Role = "owner" | "admin" | "manager" | "seller" | "viewer";
export type InvitableRole = Exclude<Role, "owner">;

export const ROLE_LABELS: Record<Role, string> = {
  owner: "Proprietário",
  admin: "Administrador",
  manager: "Gestor",
  seller: "Vendedor",
  viewer: "Leitura",
};

export const MEMBER_MANAGERS: readonly Role[] = ["owner", "admin"];

export type Organization = {
  id: string;
  name: string;
  slug: string;
  status: string;
  role: Role;
};

export type Me = {
  id: string;
  email: string | null;
  full_name: string | null;
  organizations: Organization[];
};

export type Member = {
  user_id: string;
  email: string | null;
  full_name: string | null;
  role: Role;
  created_at: string;
};

export type Invitation = {
  id: string;
  email: string;
  role: InvitableRole;
  expires_at: string;
  created_at: string;
  expired: boolean;
};

export type InvitationCreated = Invitation & { accept_url: string };

export type Page<T> = { items: T[]; total: number };

export type Lead = {
  id: string;
  full_name: string | null;
  phone_e164: string;
  source: string;
  status: string;
  score: number | null;
  temperature: string | null;
  attempts_count: number;
  next_attempt_at: string | null;
  created_at: string;
};

export type Campaign = { id: string; name: string; source: string; status: string; created_at: string };

export type Call = {
  id: string;
  lead_id: string;
  direction: string;
  status: string;
  started_at: string | null;
  ended_at: string | null;
  billable_seconds: number | null;
  created_at: string;
};

export type Agent = { id: string; name: string; status: string; voice_mode: string; created_at: string };

export type Summary = {
  members: number;
  pending_invitations: number | null;
  leads: number;
  campaigns: number;
  calls: number;
  agents: number;
};

export type AuditEntry = {
  id: number;
  created_at: string;
  actor_type: "user" | "system" | "ai" | "integration";
  actor_user_id: string | null;
  actor_name: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  diff: Record<string, unknown> | null;
  ip: string | null;
  request_id: string | null;
};

export type AuditPage = { items: AuditEntry[]; next_before_id: number | null };

/** Roteiros SPIN (services/api/sdr_api/scripts). */
export type SpinStage = "situation" | "problem" | "implication" | "need_payoff";

export const SPIN_STAGES: readonly SpinStage[] = ["situation", "problem", "implication", "need_payoff"];

export const SPIN_STAGE_LABELS: Record<SpinStage, string> = {
  situation: "Situação",
  problem: "Problema",
  implication: "Implicação",
  need_payoff: "Necessidade de solução",
};

export const SPIN_STAGE_HINTS: Record<SpinStage, string> = {
  situation: "Entender o contexto atual do lead, sem cansá-lo com perguntas óbvias.",
  problem: "Descobrir dificuldades e insatisfações.",
  implication: "Explorar o impacto e o custo dessas dificuldades.",
  need_payoff: "Levar o lead a dizer o valor de resolver.",
};

export const OPERATION_MANAGERS: readonly Role[] = ["owner", "admin", "manager"];

export type SpinScriptContent = {
  name: string;
  company_context: string;
  icp: string | null;
  stages: Record<SpinStage, { objectives: string[]; questions: string[] }>;
  objection_handlers: { objection: string; response: string }[];
  forbidden_topics: string[];
};

export type SpinScriptSummary = {
  id: string;
  name: string;
  version: number;
  is_published: boolean;
  created_at: string;
  updated_at: string;
};

export type SpinScript = SpinScriptSummary &
  SpinScriptContent & {
    versions: { id: string; version: number; is_published: boolean; updated_at: string }[];
  };

export type SpinScriptList = { items: SpinScriptSummary[]; can_edit: boolean };
