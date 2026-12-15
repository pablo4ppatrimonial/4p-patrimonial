"""Login, empresas, membros e convites pela API, de ponta a ponta.

Usa o Supabase local de verdade: as contas são criadas no Supabase Auth
(cadastro por e-mail e senha) e os tokens usados nas chamadas são os que ele
emite. O banco é o Postgres local com as migrations aplicadas.

Variáveis (ver docs/env.md):
  DATABASE_URL, REDIS_URL, SUPABASE_AUTH_URL  -> como a API usa
  SUPABASE_JWKS_URL (opcional)                -> se o JWKS não estiver em SUPABASE_AUTH_URL
  SUPABASE_AUTH_API_URL (opcional)            -> onde fazer o cadastro (padrão: SUPABASE_AUTH_URL)
  SUPABASE_ANON_KEY (opcional)                -> exigida quando o Auth é acessado pelo gateway
  DATABASE_ADMIN_URL                          -> papel postgres, só para limpar as contas de teste
"""

import asyncio
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from sdr_api.core.config import Settings
from sdr_api.main import create_app

pytestmark = pytest.mark.integration


@dataclass
class Account:
    id: str
    email: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


class AccountFactory:
    """Cria contas reais no Supabase Auth e as remove no fim do teste."""

    def __init__(self, auth_api_url: str, anon_key: str | None) -> None:
        self._url = auth_api_url
        self._headers = {"apikey": anon_key} if anon_key else {}
        self.created: list[str] = []

    def __call__(self, name: str) -> Account:
        email = f"{name}-{uuid.uuid4().hex[:10]}@example.com"
        response = httpx.post(
            f"{self._url}/signup",
            json={"email": email, "password": f"Senha-{uuid.uuid4().hex}"},
            headers=self._headers,
            timeout=10,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body.get("access_token"), "o Auth local precisa confirmar e-mails automaticamente"
        self.created.append(body["user"]["id"])
        return Account(id=body["user"]["id"], email=email, token=body["access_token"])


async def _cleanup(admin_url: str, user_ids: list[str]) -> None:
    engine = create_async_engine(
        Settings(
            database_url=admin_url, redis_url="redis://unused", supabase_auth_url="http://unused"
        ).database_url
    )
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "delete from sdr.organizations where id in "
                "(select org_id from sdr.memberships where user_id = any(cast(:ids as uuid[])))"
            ),
            {"ids": user_ids},
        )
        await conn.execute(
            text("delete from auth.users where id = any(cast(:ids as uuid[]))"), {"ids": user_ids}
        )
    await engine.dispose()


@pytest.fixture
def accounts(live_settings: Settings) -> Iterator[AccountFactory]:
    admin_url = os.environ.get("DATABASE_ADMIN_URL")
    if not admin_url:
        pytest.skip("DATABASE_ADMIN_URL não definido")
    factory = AccountFactory(
        os.environ.get("SUPABASE_AUTH_API_URL") or live_settings.supabase_auth_url,
        os.environ.get("SUPABASE_ANON_KEY"),
    )
    yield factory
    if factory.created:
        asyncio.run(_cleanup(admin_url, factory.created))


@pytest.fixture
def client(live_settings: Settings) -> Iterator[TestClient]:
    # IP de documentação (RFC 5737): aparece na auditoria como o IP do cliente.
    with TestClient(create_app(live_settings), client=("203.0.113.9", 50000)) as c:
        yield c


def _token_from(accept_url: str) -> str:
    fragment = accept_url.split("#", 1)[1]
    assert fragment.startswith("token=")
    return fragment.removeprefix("token=")


def test_sem_login_ou_com_token_invalido_recebe_401(client: TestClient) -> None:
    assert client.get("/me").status_code == 401
    bad = client.get("/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert bad.status_code == 401
    assert bad.headers["WWW-Authenticate"] == "Bearer"


def test_fluxo_completo_de_empresa_convites_e_papeis(
    client: TestClient, accounts: AccountFactory
) -> None:
    dona, convidado, estranho = accounts("dona"), accounts("convidado"), accounts("estranho")
    slug = f"empresa-{uuid.uuid4().hex[:8]}"

    # Cadastro → nenhuma empresa ainda
    me = client.get("/me", headers=dona.headers)
    assert me.status_code == 200
    assert me.json()["email"] == dona.email
    assert me.json()["organizations"] == []

    # Cria a empresa e vira owner
    created = client.post(
        "/orgs", json={"name": "Empresa Teste", "slug": slug}, headers=dona.headers
    )
    assert created.status_code == 201, created.text
    org_id = created.json()["id"]
    assert created.json()["role"] == "owner"
    dup = client.post("/orgs", json={"name": "Outra", "slug": slug}, headers=estranho.headers)
    assert dup.status_code == 409
    # A dona também tem uma segunda empresa: listas de uma empresa não podem
    # trazer as associações dela na outra.
    second = client.post(
        "/orgs", json={"name": "Segunda Empresa", "slug": f"{slug}-2"}, headers=dona.headers
    )
    assert second.status_code == 201
    orgs = client.get("/me", headers=dona.headers).json()["organizations"]
    assert sorted((o["id"], o["role"]) for o in orgs) == sorted(
        [(org_id, "owner"), (second.json()["id"], "owner")]
    )

    # Quem não é membro não enxerga a empresa (404, sem revelar que existe)
    for path in (f"/orgs/{org_id}", f"/orgs/{org_id}/members", f"/orgs/{org_id}/invitations"):
        assert client.get(path, headers=estranho.headers).status_code == 404

    # Convite
    invite = client.post(
        f"/orgs/{org_id}/invitations",
        json={"email": convidado.email, "role": "seller"},
        headers=dona.headers,
    )
    assert invite.status_code == 201, invite.text
    token = _token_from(invite.json()["accept_url"])
    assert "token" not in client.get(f"/orgs/{org_id}/invitations", headers=dona.headers).text
    again = client.post(
        f"/orgs/{org_id}/invitations",
        json={"email": convidado.email, "role": "viewer"},
        headers=dona.headers,
    )
    assert again.status_code == 409
    as_owner = client.post(
        f"/orgs/{org_id}/invitations",
        json={"email": "x@example.com", "role": "owner"},
        headers=dona.headers,
    )
    assert as_owner.status_code == 422

    # Só o dono do e-mail aceita; o token vale uma vez
    stolen = client.post("/invitations/accept", json={"token": token}, headers=estranho.headers)
    assert stolen.status_code == 403
    accepted = client.post("/invitations/accept", json={"token": token}, headers=convidado.headers)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"org_id": org_id, "role": "seller"}
    reused = client.post("/invitations/accept", json={"token": token}, headers=convidado.headers)
    assert reused.status_code == 404

    # Membros (com e-mail vindo do Auth)
    for viewer in (convidado, dona):
        members = client.get(f"/orgs/{org_id}/members", headers=viewer.headers)
        assert members.status_code == 200
        assert sorted((m["email"], m["role"]) for m in members.json()) == sorted(
            [(dona.email, "owner"), (convidado.email, "seller")]
        )

    # Seller não gerencia membros nem convites
    assert (
        client.post(
            f"/orgs/{org_id}/invitations",
            json={"email": "y@example.com", "role": "viewer"},
            headers=convidado.headers,
        ).status_code
        == 403
    )
    assert client.get(f"/orgs/{org_id}/invitations", headers=convidado.headers).status_code == 403
    assert (
        client.patch(
            f"/orgs/{org_id}/members/{dona.id}", json={"role": "viewer"}, headers=convidado.headers
        ).status_code
        == 403
    )

    # Owner promove a admin; admin não mexe com owner
    promoted = client.patch(
        f"/orgs/{org_id}/members/{convidado.id}", json={"role": "admin"}, headers=dona.headers
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"
    assert (
        client.patch(
            f"/orgs/{org_id}/members/{convidado.id}",
            json={"role": "owner"},
            headers=convidado.headers,
        ).status_code
        == 403
    )
    assert (
        client.delete(f"/orgs/{org_id}/members/{dona.id}", headers=convidado.headers).status_code
        == 403
    )

    # Último owner não sai nem é rebaixado
    demote = client.patch(
        f"/orgs/{org_id}/members/{dona.id}", json={"role": "admin"}, headers=dona.headers
    )
    assert demote.status_code == 409
    leave = client.delete(f"/orgs/{org_id}/members/{dona.id}", headers=dona.headers)
    assert leave.status_code == 409

    # Revogar convite pendente
    pending = client.post(
        f"/orgs/{org_id}/invitations",
        json={"email": "pendente@example.com", "role": "viewer"},
        headers=convidado.headers,  # admin também convida
    )
    assert pending.status_code == 201
    inv_id = pending.json()["id"]
    assert (
        client.delete(f"/orgs/{org_id}/invitations/{inv_id}", headers=dona.headers).status_code
        == 204
    )
    assert (
        client.delete(f"/orgs/{org_id}/invitations/{inv_id}", headers=dona.headers).status_code
        == 404
    )

    # Empresa do estranho: a dona não alcança membros de fora da própria empresa
    other = client.post(
        "/orgs", json={"name": "Empresa do Estranho", "slug": f"{slug}-x"}, headers=estranho.headers
    )
    assert other.status_code == 201
    other_id = other.json()["id"]
    assert client.get(f"/orgs/{other_id}/members", headers=dona.headers).status_code == 404
    outsider = client.patch(
        f"/orgs/{org_id}/members/{estranho.id}", json={"role": "viewer"}, headers=dona.headers
    )
    assert outsider.status_code == 404

    # Membro sai por conta própria
    assert (
        client.delete(
            f"/orgs/{org_id}/members/{convidado.id}", headers=convidado.headers
        ).status_code
        == 204
    )
    assert client.get(f"/orgs/{org_id}", headers=convidado.headers).status_code == 404


async def _insert_lead(admin_url: str, org_id: str) -> None:
    engine = create_async_engine(
        Settings(
            database_url=admin_url, redis_url="redis://unused", supabase_auth_url="http://unused"
        ).database_url
    )
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "insert into sdr.leads (org_id, phone_e164, source, full_name) "
                "values (:org, '+5511987654321', 'manual', 'Lead de Teste')"
            ),
            {"org": org_id},
        )
    await engine.dispose()


def test_listas_da_operacao_mostram_so_a_empresa_ativa(
    client: TestClient, accounts: AccountFactory
) -> None:
    ana, bia = accounts("ana"), accounts("bia")
    slug = f"op-{uuid.uuid4().hex[:8]}"
    org_a = client.post(
        "/orgs", json={"name": "Empresa A", "slug": f"{slug}-a"}, headers=ana.headers
    )
    org_b = client.post(
        "/orgs", json={"name": "Empresa B", "slug": f"{slug}-b"}, headers=bia.headers
    )
    a_id, b_id = org_a.json()["id"], org_b.json()["id"]
    asyncio.run(_insert_lead(os.environ["DATABASE_ADMIN_URL"], a_id))

    leads_a = client.get(f"/orgs/{a_id}/leads", headers=ana.headers).json()
    assert leads_a["total"] == 1
    assert leads_a["items"][0]["full_name"] == "Lead de Teste"
    assert client.get(f"/orgs/{b_id}/leads", headers=bia.headers).json() == {
        "items": [],
        "total": 0,
    }
    assert client.get(f"/orgs/{a_id}/leads", headers=bia.headers).status_code == 404
    for kind in ("campaigns", "calls", "agents"):
        page = client.get(f"/orgs/{a_id}/{kind}", headers=ana.headers)
        assert page.status_code == 200
        assert page.json() == {"items": [], "total": 0}

    summary = client.get(f"/orgs/{a_id}/summary", headers=ana.headers).json()
    assert summary == {
        "members": 1,
        "pending_invitations": 0,
        "leads": 1,
        "campaigns": 0,
        "calls": 0,
        "agents": 0,
    }


def test_acoes_sensiveis_aparecem_na_auditoria(
    client: TestClient, accounts: AccountFactory
) -> None:
    dona, convidado, estranho = accounts("dona"), accounts("convidado"), accounts("estranho")
    org = client.post(
        "/orgs",
        json={"name": "Empresa Auditada", "slug": f"aud-{uuid.uuid4().hex[:8]}"},
        headers=dona.headers,
    ).json()["id"]
    invite = client.post(
        f"/orgs/{org}/invitations",
        json={"email": convidado.email, "role": "seller"},
        headers=dona.headers,
    )
    token = _token_from(invite.json()["accept_url"])
    assert (
        client.post(
            "/invitations/accept", json={"token": token}, headers=convidado.headers
        ).status_code
        == 200
    )
    patch = client.patch(
        f"/orgs/{org}/members/{convidado.id}",
        json={"role": "viewer"},
        headers={**dona.headers, "X-Request-ID": "teste-auditoria-1"},
    )
    assert patch.status_code == 200

    page = client.get(f"/orgs/{org}/audit-logs", headers=dona.headers)
    assert page.status_code == 200
    items = page.json()["items"]
    actions = [i["action"] for i in items]
    for expected in (
        "organizations.insert",
        "memberships.insert",
        "invitations.insert",
        "invitations.update",
        "memberships.update",
    ):
        assert expected in actions, actions
    assert [i["id"] for i in items] == sorted((i["id"] for i in items), reverse=True)

    role_change = next(i for i in items if i["action"] == "memberships.update")
    assert role_change["request_id"] == "teste-auditoria-1"
    assert role_change["actor_email"] == dona.email
    assert role_change["actor_type"] == "user"
    assert role_change["ip"] == "203.0.113.9"
    assert role_change["diff"] == {"alteracoes": {"role": {"de": "seller", "para": "viewer"}}}

    accepted = next(
        i for i in items if i["action"] == "memberships.insert" and i["entity_id"] == convidado.id
    )
    assert accepted["actor_email"] == convidado.email
    assert all("token_hash" not in str(i["diff"]) for i in items)
    assert token not in page.text

    # Paginação
    first = client.get(f"/orgs/{org}/audit-logs?limit=2", headers=dona.headers).json()
    assert len(first["items"]) == 2 and first["next_before_id"] == first["items"][-1]["id"]
    rest = client.get(
        f"/orgs/{org}/audit-logs?before_id={first['next_before_id']}", headers=dona.headers
    ).json()
    assert [i["id"] for i in first["items"] + rest["items"]] == [i["id"] for i in items]
    assert rest["next_before_id"] is None

    # Quem não é owner/admin não vê; quem é de fora nem sabe que a empresa existe.
    assert client.get(f"/orgs/{org}/audit-logs", headers=convidado.headers).status_code == 403
    assert client.get(f"/orgs/{org}/audit-logs", headers=estranho.headers).status_code == 404


def test_roteiros_spin_rascunho_publicacao_e_versoes(
    client: TestClient, accounts: AccountFactory
) -> None:
    dona, vendedor, estranho = accounts("dona"), accounts("vendedor"), accounts("estranho")
    org = client.post(
        "/orgs",
        json={"name": "Empresa Roteiro", "slug": f"rot-{uuid.uuid4().hex[:8]}"},
        headers=dona.headers,
    ).json()["id"]
    invite = client.post(
        f"/orgs/{org}/invitations",
        json={"email": vendedor.email, "role": "seller"},
        headers=dona.headers,
    )
    token = _token_from(invite.json()["accept_url"])
    client.post("/invitations/accept", json={"token": token}, headers=vendedor.headers)
    base = f"/orgs/{org}/spin-scripts"

    template = client.get(f"{base}/template", headers=dona.headers)
    assert template.status_code == 200
    body = template.json()
    assert body["company_context"] == ""  # o modelo não inventa dados da empresa
    body["name"] = "Prospecção PME"
    body["company_context"] = "Consultoria de gestão para pequenas empresas."

    # Validação do conteúdo vem do núcleo (mensagem em português)
    sem_objetivo = {**body, "stages": {**body["stages"], "problem": {"objectives": []}}}
    bad = client.post(base, json=sem_objetivo, headers=dona.headers)
    assert bad.status_code == 422
    assert "problem" in bad.text.lower() or "problema" in bad.text.lower()

    # Seller lê, mas não edita
    assert client.post(base, json=body, headers=vendedor.headers).status_code == 403

    created = client.post(base, json=body, headers=dona.headers)
    assert created.status_code == 201, created.text
    v1 = created.json()
    assert (v1["version"], v1["is_published"]) == (1, False)
    assert client.post(base, json=body, headers=dona.headers).status_code == 409

    # Rascunho: edita; o nome não muda
    body["company_context"] = "Contexto revisado da empresa."
    edited = client.put(f"{base}/{v1['id']}", json=body, headers=dona.headers)
    assert edited.status_code == 200, edited.text
    assert edited.json()["company_context"] == "Contexto revisado da empresa."
    renamed = client.put(f"{base}/{v1['id']}", json={**body, "name": "Outro"}, headers=dona.headers)
    assert renamed.status_code == 422

    # Publica; versão publicada é imutável e não se exclui
    published = client.post(f"{base}/{v1['id']}/publish", headers=dona.headers)
    assert published.status_code == 200 and published.json()["is_published"] is True
    assert client.put(f"{base}/{v1['id']}", json=body, headers=dona.headers).status_code == 409
    assert client.delete(f"{base}/{v1['id']}", headers=dona.headers).status_code == 409

    # Nova versão a partir da publicada; publicar a v2 despublica a v1
    v2 = client.post(f"{base}/{v1['id']}/versions", json=body, headers=dona.headers)
    assert v2.status_code == 201, v2.text
    v2_id = v2.json()["id"]
    assert v2.json()["version"] == 2
    assert client.post(f"{base}/{v2_id}/publish", headers=dona.headers).status_code == 200
    detail = client.get(f"{base}/{v2_id}", headers=vendedor.headers).json()
    assert [(v["version"], v["is_published"]) for v in detail["versions"]] == [
        (2, True),
        (1, False),
    ]

    # Rascunho v3 pode ser excluído
    v3 = client.post(f"{base}/{v2_id}/versions", json=body, headers=dona.headers).json()
    assert client.delete(f"{base}/{v3['id']}", headers=dona.headers).status_code == 204
    assert client.get(f"{base}/{v3['id']}", headers=dona.headers).status_code == 404

    listing = client.get(base, headers=vendedor.headers).json()
    assert listing["can_edit"] is False
    assert [(i["version"], i["is_published"]) for i in listing["items"]] == [
        (2, True),
        (1, False),
    ]

    # Fora da empresa: nada aparece
    assert client.get(base, headers=estranho.headers).status_code == 404
    assert client.get(f"{base}/{v2_id}", headers=estranho.headers).status_code == 404

    # Auditoria registra a publicação
    actions = [
        i["action"]
        for i in client.get(f"/orgs/{org}/audit-logs?limit=100", headers=dona.headers).json()[
            "items"
        ]
    ]
    assert "spin_scripts.insert" in actions and "spin_scripts.update" in actions
