"""Validação dos tokens de sessão emitidos pelo Supabase Auth.

O Supabase assina os tokens com chave assimétrica (ES256 ou RS256) e publica as
chaves públicas em JWKS. A API só precisa da URL pública: nenhum segredo do
Supabase fica no servidor da API.
"""

import asyncio
import time
from dataclasses import dataclass
from uuid import UUID

import httpx
import jwt

ALLOWED_ALGORITHMS = frozenset({"ES256", "RS256"})
AUDIENCE = "authenticated"
CLOCK_SKEW_SECONDS = 30
# Intervalo mínimo entre buscas do JWKS motivadas por "kid" desconhecido,
# para um token forjado não virar uma enxurrada de requisições ao Supabase.
MIN_REFRESH_INTERVAL_SECONDS = 30.0


class InvalidTokenError(Exception):
    """Token ausente, malformado, expirado ou com assinatura inválida (HTTP 401)."""


class AuthUnavailableError(Exception):
    """Não foi possível obter as chaves públicas do Supabase Auth (HTTP 503)."""


@dataclass(frozen=True)
class AuthUser:
    id: UUID
    email: str | None


class TokenVerifier:
    def __init__(
        self,
        *,
        jwks_url: str,
        issuer: str,
        http: httpx.AsyncClient,
        cache_seconds: int = 600,
    ) -> None:
        self._jwks_url = jwks_url
        self._issuer = issuer
        self._http = http
        self._cache_seconds = cache_seconds
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = 0.0
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> AuthUser:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("token malformado") from exc

        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in ALLOWED_ALGORITHMS:
            raise InvalidTokenError(f"algoritmo não aceito: {alg}")
        if not isinstance(kid, str) or not kid:
            raise InvalidTokenError("token sem kid")

        key = await self._key_for(kid)
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[alg],
                audience=AUDIENCE,
                issuer=self._issuer,
                leeway=CLOCK_SKEW_SECONDS,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(str(exc)) from exc

        # Só sessões de usuário: recusa tokens 'anon' e 'service_role'.
        if claims.get("role") != "authenticated":
            raise InvalidTokenError("token não é de um usuário autenticado")
        try:
            user_id = UUID(claims["sub"])
        except (ValueError, TypeError) as exc:
            raise InvalidTokenError("sub inválido") from exc
        email = claims.get("email")
        return AuthUser(id=user_id, email=email if isinstance(email, str) else None)

    async def _key_for(self, kid: str) -> jwt.PyJWK:
        now = time.monotonic()
        expired = now - self._fetched_at > self._cache_seconds
        if kid in self._keys and not expired:
            return self._keys[kid]

        async with self._lock:
            now = time.monotonic()
            expired = now - self._fetched_at > self._cache_seconds
            recently = now - self._fetched_at < MIN_REFRESH_INTERVAL_SECONDS
            if expired or (kid not in self._keys and not recently):
                try:
                    await self._refresh()
                except AuthUnavailableError:
                    # Supabase fora do ar: segue com a chave já conhecida, se houver.
                    if kid not in self._keys:
                        raise
        try:
            return self._keys[kid]
        except KeyError:
            raise InvalidTokenError("chave de assinatura desconhecida") from None

    async def _refresh(self) -> None:
        try:
            response = await self._http.get(self._jwks_url)
            response.raise_for_status()
            jwk_set = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWTError) as exc:
            raise AuthUnavailableError(f"falha ao obter JWKS: {type(exc).__name__}") from exc
        self._keys = {
            k.key_id: k for k in jwk_set.keys if k.key_id and k.algorithm_name in ALLOWED_ALGORITHMS
        }
        self._fetched_at = time.monotonic()
