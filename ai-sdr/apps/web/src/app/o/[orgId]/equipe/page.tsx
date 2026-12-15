import { Suspense } from "react";

import { Badge, Card, PageHeader, SkeletonRows, formatDate } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { getOrganization } from "@/lib/org";
import { type Invitation, MEMBER_MANAGERS, type Me, type Member, ROLE_LABELS, type Role } from "@/lib/types";

import { InviteForm, RemoveMemberButton, RevokeInvitationButton, RoleSelect } from "./team-forms";

export const metadata = { title: "Equipe · AI SDR" };

const ALL_ROLES: Role[] = ["owner", "admin", "manager", "seller", "viewer"];

/** Papéis que `actor` pode atribuir a quem hoje tem `target` (mesma regra da API). */
function assignableRoles(actor: Role, target: Role): Role[] {
  if (!MEMBER_MANAGERS.includes(actor)) return [];
  if (actor === "owner") return ALL_ROLES;
  return target === "owner" ? [] : ALL_ROLES.filter((r) => r !== "owner");
}

async function Team({ params }: { params: Promise<{ orgId: string }> }) {
  const { orgId } = await params;
  const [org, me, members] = await Promise.all([
    getOrganization(orgId),
    apiFetch<Me>("/me"),
    apiFetch<Member[]>(`/orgs/${orgId}/members`),
  ]);
  const canManage = MEMBER_MANAGERS.includes(org.role);
  const invitations = canManage ? await apiFetch<Invitation[]>(`/orgs/${orgId}/invitations`) : [];

  return (
    <>
      <Card className="overflow-hidden">
        <h2 className="border-b border-white/5 px-5 py-3 text-sm font-semibold text-zinc-100">
          Membros <span className="font-normal text-zinc-500">({members.length})</span>
        </h2>
        <ul className="divide-y divide-white/5">
          {members.map((m) => {
            const isSelf = m.user_id === me.id;
            const allowed = assignableRoles(org.role, m.role);
            const canRemove = isSelf || (canManage && (m.role !== "owner" || org.role === "owner"));
            return (
              <li key={m.user_id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                <div className="min-w-0">
                  <p className="truncate text-sm text-zinc-100">
                    {m.full_name ?? m.email}
                    {isSelf && <span className="ml-2 text-xs text-zinc-500">(você)</span>}
                  </p>
                  <p className="truncate text-xs text-zinc-500">
                    {m.email} · desde {formatDate(m.created_at)}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  {allowed.length > 0 ? (
                    <RoleSelect orgId={orgId} userId={m.user_id} role={m.role} allowed={allowed} />
                  ) : (
                    <Badge tone="indigo">{ROLE_LABELS[m.role]}</Badge>
                  )}
                  {canRemove && (
                    <RemoveMemberButton orgId={orgId} userId={m.user_id} isSelf={isSelf} name={m.full_name ?? m.email ?? "membro"} />
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </Card>

      {canManage ? (
        <>
          <Card className="p-5">
            <h2 className="text-sm font-semibold text-zinc-100">Convidar pessoa</h2>
            <p className="mb-4 mt-1 text-xs text-zinc-500">
              A pessoa precisa entrar (ou criar conta) com este mesmo e-mail para aceitar. O envio
              automático por e-mail ainda não existe: copie o link e mande para ela.
            </p>
            <InviteForm orgId={orgId} />
          </Card>
          <Card className="overflow-hidden">
            <h2 className="border-b border-white/5 px-5 py-3 text-sm font-semibold text-zinc-100">
              Convites pendentes <span className="font-normal text-zinc-500">({invitations.length})</span>
            </h2>
            {invitations.length === 0 ? (
              <p className="px-5 py-4 text-sm text-zinc-500">Nenhum convite pendente.</p>
            ) : (
              <ul className="divide-y divide-white/5">
                {invitations.map((inv) => (
                  <li key={inv.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                    <div>
                      <p className="text-sm text-zinc-100">{inv.email}</p>
                      <p className="text-xs text-zinc-500">
                        {ROLE_LABELS[inv.role]} · {inv.expired ? "venceu em" : "vale até"} {formatDate(inv.expires_at)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {inv.expired && <Badge tone="amber">Vencido</Badge>}
                      <RevokeInvitationButton orgId={orgId} invitationId={inv.id} email={inv.email} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      ) : (
        <p className="text-sm text-zinc-500">Só proprietários e administradores convidam pessoas e mudam papéis.</p>
      )}
    </>
  );
}

export default function TeamPage({ params }: PageProps<"/o/[orgId]/equipe">) {
  return (
    <>
      <PageHeader title="Equipe" description="Quem tem acesso a esta empresa e com qual papel." />
      <Suspense fallback={<SkeletonRows rows={4} />}>
        <Team params={params} />
      </Suspense>
    </>
  );
}
