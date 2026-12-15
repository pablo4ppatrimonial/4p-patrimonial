/** Rótulos em português para os valores guardados no banco. */

export const LEAD_STATUS: Record<string, string> = {
  new: "Novo",
  queued: "Na fila",
  calling: "Em ligação",
  contacted: "Contatado",
  qualified: "Qualificado",
  disqualified: "Desqualificado",
  handed_off: "Com vendedor",
  scheduled: "Agendado",
  opted_out: "Pediu para sair",
  unreachable: "Sem contato",
};

export const TEMPERATURE: Record<string, { label: string; tone: "red" | "amber" | "indigo" }> = {
  hot: { label: "Quente", tone: "red" },
  warm: { label: "Morno", tone: "amber" },
  cold: { label: "Frio", tone: "indigo" },
};

export const SOURCE: Record<string, string> = {
  meta_lead_ads: "Meta Lead Ads",
  webhook: "Webhook",
  csv: "Planilha",
  manual: "Manual",
  whatsapp: "WhatsApp",
};

export const CAMPAIGN_STATUS: Record<string, string> = {
  active: "Ativa",
  paused: "Pausada",
  archived: "Arquivada",
};

export const CALL_STATUS: Record<string, string> = {
  queued: "Na fila",
  dialing: "Discando",
  ringing: "Chamando",
  in_progress: "Em andamento",
  completed: "Concluída",
};

export const AGENT_STATUS: Record<string, string> = {
  draft: "Rascunho",
  active: "Ativo",
  paused: "Pausado",
};

export function label(map: Record<string, string>, value: string): string {
  return map[value] ?? value;
}

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return "—";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}min ${s.toString().padStart(2, "0")}s`;
}
