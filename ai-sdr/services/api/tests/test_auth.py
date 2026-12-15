"""Validação de tokens do Supabase Auth.

As chaves são geradas no próprio teste e o JWKS é servido por um transporte
HTTP em memória (httpx.MockTransport), sem rede. O teste de integração
(test_orgs_api.py) usa tokens reais emitidos pelo Supabase Auth local.
"""

import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from sdr_api.core.auth import AuthUnavailableError, InvalidTokenError, TokenVerifier

ISSUER = "http://auth.test/auth/v1"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"


def _make_key(kid: str) -> tuple[ec.EllipticCurvePrivateKey, dict[str, Any]]:
    private = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
    public_jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
    return private, public_jwk


KEY, JWK = _make_key("chave-1")
OTHER_KEY, OTHER_JWK = _make_key("chave-2")


def _claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    claims = {
        "sub": str(uuid.uuid4()),
        "email": "pessoa@teste.local",
        "role": "authenticated",
        "aud": "authenticated",
        "iss": ISSUER,
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    return claims


def _token(claims: dict[str, Any], key: Any = KEY, kid: str = "chave-1", alg: str = "ES256") -> str:
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


class JwksServer:
    """Conta as buscas ao JWKS e permite simular o Supabase fora do ar."""

    def __init__(self, keys: list[dict[str, Any]]) -> None:
        self.keys = keys
        self.calls = 0
        self.down = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == JWKS_URL
        self.calls += 1
        if self.down:
            return httpx.Response(503)
        return httpx.Response(200, json={"keys": self.keys})


@pytest.fixture
def server() -> JwksServer:
    return JwksServer([JWK])


@pytest.fixture
def make_verifier(server: JwksServer) -> Callable[..., TokenVerifier]:
    def factory(cache_seconds: int = 600) -> TokenVerifier:
        http = httpx.AsyncClient(transport=httpx.MockTransport(server.handler))
        return TokenVerifier(
            jwks_url=JWKS_URL, issuer=ISSUER, http=http, cache_seconds=cache_seconds
        )

    return factory


async def test_token_valido_retorna_o_usuario(make_verifier: Callable[..., TokenVerifier]) -> None:
    claims = _claims()
    user = await make_verifier().verify(_token(claims))
    assert str(user.id) == claims["sub"]
    assert user.email == "pessoa@teste.local"


@pytest.mark.parametrize(
    ("descricao", "claims"),
    [
        ("vencido", {"exp": int(time.time()) - 120}),
        ("outro emissor", {"iss": "http://outro-projeto/auth/v1"}),
        ("outro público", {"aud": "outra-coisa"}),
        ("chave anon", {"role": "anon"}),
        ("chave service_role", {"role": "service_role"}),
        ("sub não é uuid", {"sub": "admin"}),
    ],
)
async def test_tokens_recusados(
    make_verifier: Callable[..., TokenVerifier], descricao: str, claims: dict[str, Any]
) -> None:
    with pytest.raises(InvalidTokenError):
        await make_verifier().verify(_token(_claims(**claims)))


async def test_assinatura_de_outra_chave_com_mesmo_kid_e_recusada(
    make_verifier: Callable[..., TokenVerifier],
) -> None:
    with pytest.raises(InvalidTokenError):
        await make_verifier().verify(_token(_claims(), key=OTHER_KEY, kid="chave-1"))


async def test_algoritmo_simetrico_e_recusado(make_verifier: Callable[..., TokenVerifier]) -> None:
    # Ataque clássico: assinar com HS256 usando a chave pública como segredo.
    forged = jwt.encode(
        _claims(),
        "segredo-qualquer-com-32-bytes-ou-mais!!",
        algorithm="HS256",
        headers={"kid": "chave-1"},
    )
    with pytest.raises(InvalidTokenError):
        await make_verifier().verify(forged)


async def test_token_malformado(make_verifier: Callable[..., TokenVerifier]) -> None:
    with pytest.raises(InvalidTokenError):
        await make_verifier().verify("isto-nao-e-um-jwt")


async def test_chaves_ficam_em_cache(
    make_verifier: Callable[..., TokenVerifier], server: JwksServer
) -> None:
    verifier = make_verifier()
    for _ in range(5):
        await verifier.verify(_token(_claims()))
    assert server.calls == 1


async def test_kid_desconhecido_nao_dispara_buscas_em_sequencia(
    make_verifier: Callable[..., TokenVerifier], server: JwksServer
) -> None:
    verifier = make_verifier()
    await verifier.verify(_token(_claims()))
    for _ in range(5):
        with pytest.raises(InvalidTokenError):
            await verifier.verify(_token(_claims(), key=OTHER_KEY, kid="chave-2"))
    assert server.calls == 1


async def test_rotacao_de_chave_e_aceita_depois_do_cache(
    make_verifier: Callable[..., TokenVerifier], server: JwksServer
) -> None:
    verifier = make_verifier(cache_seconds=30)
    await verifier.verify(_token(_claims()))
    server.keys = [JWK, OTHER_JWK]
    verifier._fetched_at -= 31  # simula o cache vencido
    user = await verifier.verify(_token(_claims(), key=OTHER_KEY, kid="chave-2"))
    assert user.email == "pessoa@teste.local"


async def test_supabase_fora_do_ar_sem_chave_conhecida(
    make_verifier: Callable[..., TokenVerifier], server: JwksServer
) -> None:
    server.down = True
    with pytest.raises(AuthUnavailableError):
        await make_verifier().verify(_token(_claims()))


async def test_supabase_fora_do_ar_usa_chave_ja_conhecida(
    make_verifier: Callable[..., TokenVerifier], server: JwksServer
) -> None:
    verifier = make_verifier(cache_seconds=30)
    await verifier.verify(_token(_claims()))
    server.down = True
    verifier._fetched_at -= 31
    user = await verifier.verify(_token(_claims()))
    assert user.email == "pessoa@teste.local"
