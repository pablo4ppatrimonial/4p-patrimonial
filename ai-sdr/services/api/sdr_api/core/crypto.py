"""Criptografia de envelope para credenciais de terceiros (AES-256-GCM).

Cada segredo ganha uma chave de dados (DEK) aleatória de 256 bits, usada uma
única vez para cifrar o valor. A DEK é cifrada pela chave mestra (KEK), que
fica fora do banco (variável `SECRETS_MASTER_KEYS`). O banco guarda só o
envelope; quem tem acesso ao banco, a um backup ou a um dump não lê nada.

As duas cifragens usam como dado associado (AAD) a empresa, o id e o tipo do
segredo. Copiar o envelope para outra linha, outra empresa ou outro tipo faz a
abertura falhar: o texto cifrado fica preso ao lugar onde foi gravado.

Formato (versão 1), em bytes:
    [0]        versão do formato = 0x01
    [1:13]     nonce da KEK
    [13:61]    DEK cifrada (32) + tag (16)
    [61:73]    nonce da DEK
    [73:]      valor cifrado + tag (16)

Rotação: as chaves mestras têm versão (`1:<chave>,2:<chave>`). Grava-se sempre
com a versão ativa; abre-se com a versão registrada na linha. `rewrap` troca só
a cifragem da DEK, sem tocar no valor.
"""

import base64
import os
from dataclasses import dataclass
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT_V1 = 0x01
_NONCE = 12
_KEY = 32
_TAG = 16
_WRAPPED = _KEY + _TAG
_HEADER = 1 + _NONCE + _WRAPPED + _NONCE
MAX_SECRET_BYTES = 16 * 1024


class SecretsUnavailableError(Exception):
    """Criptografia não configurada (falta SECRETS_MASTER_KEYS)."""


class DecryptionError(Exception):
    """Envelope adulterado, fora do lugar ou cifrado com outra chave."""


def parse_master_keys(value: str) -> dict[int, bytes]:
    """Lê `1:<base64>,2:<base64>`. Cada chave deve ter exatamente 32 bytes."""
    keys: dict[int, bytes] = {}
    for item in (part.strip() for part in value.split(",")):
        if not item:
            continue
        version_text, sep, encoded = item.partition(":")
        if not sep or not version_text.strip().isdigit():
            raise ValueError("use o formato <versão>:<chave em base64>, ex.: 1:AbC...")
        version = int(version_text)
        if version < 1:
            raise ValueError("a versão da chave começa em 1")
        if version in keys:
            raise ValueError(f"versão {version} repetida")
        try:
            key = base64.b64decode(encoded.strip(), validate=True)
        except ValueError as exc:
            raise ValueError(f"chave da versão {version} não é base64 válido") from exc
        if len(key) != _KEY:
            raise ValueError(f"chave da versão {version} deve ter 32 bytes (tem {len(key)})")
        keys[version] = key
    if not keys:
        raise ValueError("nenhuma chave informada")
    return keys


def generate_master_key() -> str:
    """Chave nova em base64 (para `make secrets-key` e para a rotação)."""
    return base64.b64encode(os.urandom(_KEY)).decode()


def _aad(org_id: UUID, secret_id: UUID, kind: str) -> bytes:
    return f"sdr.secret.v1|{org_id}|{secret_id}|{kind}".encode()


@dataclass(frozen=True)
class Keyring:
    keys: dict[int, bytes]
    active_version: int

    def __post_init__(self) -> None:
        if self.active_version not in self.keys:
            raise ValueError(f"a versão ativa {self.active_version} não está entre as chaves")

    @classmethod
    def from_config(cls, master_keys: str, active_version: int | None = None) -> "Keyring":
        keys = parse_master_keys(master_keys)
        return cls(keys=keys, active_version=active_version or max(keys))

    def _kek(self, version: int) -> AESGCM:
        try:
            return AESGCM(self.keys[version])
        except KeyError:
            raise DecryptionError(f"chave mestra versão {version} não configurada") from None

    def seal(self, plaintext: str, *, org_id: UUID, secret_id: UUID, kind: str) -> bytes:
        data = plaintext.encode()
        if not data:
            raise ValueError("segredo vazio")
        if len(data) > MAX_SECRET_BYTES:
            raise ValueError("segredo grande demais")
        aad = _aad(org_id, secret_id, kind)
        dek = AESGCM.generate_key(bit_length=256)
        kek_nonce, dek_nonce = os.urandom(_NONCE), os.urandom(_NONCE)
        wrapped = self._kek(self.active_version).encrypt(kek_nonce, dek, aad)
        body = AESGCM(dek).encrypt(dek_nonce, data, aad)
        return bytes([FORMAT_V1]) + kek_nonce + wrapped + dek_nonce + body

    def _unwrap(self, envelope: bytes, version: int, aad: bytes) -> bytes:
        if len(envelope) <= _HEADER + _TAG or envelope[0] != FORMAT_V1:
            raise DecryptionError("formato de envelope desconhecido")
        kek_nonce, wrapped = envelope[1:13], envelope[13:61]
        try:
            return self._kek(version).decrypt(kek_nonce, wrapped, aad)
        except InvalidTag:
            raise DecryptionError("envelope não confere com a chave ou com o lugar") from None

    def open(
        self, envelope: bytes, *, key_version: int, org_id: UUID, secret_id: UUID, kind: str
    ) -> str:
        aad = _aad(org_id, secret_id, kind)
        dek = self._unwrap(envelope, key_version, aad)
        try:
            data = AESGCM(dek).decrypt(envelope[61:73], envelope[73:], aad)
        except InvalidTag:
            raise DecryptionError("conteúdo do segredo adulterado") from None
        return data.decode()

    def rewrap(
        self, envelope: bytes, *, key_version: int, org_id: UUID, secret_id: UUID, kind: str
    ) -> bytes:
        """Recifra a DEK com a chave ativa; o valor cifrado não muda."""
        aad = _aad(org_id, secret_id, kind)
        dek = self._unwrap(envelope, key_version, aad)
        kek_nonce = os.urandom(_NONCE)
        wrapped = self._kek(self.active_version).encrypt(kek_nonce, dek, aad)
        return bytes([FORMAT_V1]) + kek_nonce + wrapped + envelope[61:]
