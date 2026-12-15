import base64
import uuid

import pytest

from sdr_api.core.crypto import (
    DecryptionError,
    Keyring,
    generate_master_key,
    parse_master_keys,
)

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_ORG = uuid.UUID("22222222-2222-4222-8222-222222222222")
SID = uuid.UUID("33333333-3333-4333-8333-333333333333")


def keyring(*versions: int, active: int | None = None) -> Keyring:
    keys = ",".join(f"{v}:{generate_master_key()}" for v in versions)
    return Keyring.from_config(keys, active)


def test_seal_open_roundtrip_and_no_plaintext_in_envelope() -> None:
    kr = keyring(1)
    value = "AC-token-super-secreto-123"
    env = kr.seal(value, org_id=ORG, secret_id=SID, kind="twilio_auth_token")
    assert value.encode() not in env
    assert env[0] == 1 and len(env) >= 90
    assert kr.open(env, key_version=1, org_id=ORG, secret_id=SID, kind="twilio_auth_token") == value


def test_same_value_gives_different_envelopes() -> None:
    kr = keyring(1)
    a = kr.seal("x" * 20, org_id=ORG, secret_id=SID, kind="k")
    b = kr.seal("x" * 20, org_id=ORG, secret_id=SID, kind="k")
    assert a != b


@pytest.mark.parametrize(
    "where",
    [
        {"org_id": OTHER_ORG, "secret_id": SID, "kind": "k"},
        {"org_id": ORG, "secret_id": uuid.uuid4(), "kind": "k"},
        {"org_id": ORG, "secret_id": SID, "kind": "outro"},
    ],
)
def test_envelope_is_bound_to_org_id_and_kind(where: dict) -> None:
    kr = keyring(1)
    env = kr.seal("valor", org_id=ORG, secret_id=SID, kind="k")
    with pytest.raises(DecryptionError):
        kr.open(env, key_version=1, **where)


@pytest.mark.parametrize("position", [0, 5, 30, 65, -1])
def test_tampering_is_detected(position: int) -> None:
    kr = keyring(1)
    env = bytearray(kr.seal("valor", org_id=ORG, secret_id=SID, kind="k"))
    env[position] ^= 0x01
    with pytest.raises(DecryptionError):
        kr.open(bytes(env), key_version=1, org_id=ORG, secret_id=SID, kind="k")


def test_wrong_master_key_fails() -> None:
    env = keyring(1).seal("valor", org_id=ORG, secret_id=SID, kind="k")
    with pytest.raises(DecryptionError):
        keyring(1).open(env, key_version=1, org_id=ORG, secret_id=SID, kind="k")


def test_rotation_rewrap_keeps_value_and_old_key_no_longer_needed() -> None:
    k1, k2 = generate_master_key(), generate_master_key()
    old = Keyring.from_config(f"1:{k1}")
    env = old.seal("valor", org_id=ORG, secret_id=SID, kind="k")

    both = Keyring.from_config(f"1:{k1},2:{k2}")
    assert both.active_version == 2
    new_env = both.rewrap(env, key_version=1, org_id=ORG, secret_id=SID, kind="k")
    assert new_env[61:] == env[61:]  # valor cifrado não muda, só a DEK

    only_new = Keyring.from_config(f"2:{k2}")
    assert only_new.open(new_env, key_version=2, org_id=ORG, secret_id=SID, kind="k") == "valor"
    with pytest.raises(DecryptionError, match="não configurada"):
        only_new.open(env, key_version=1, org_id=ORG, secret_id=SID, kind="k")


def test_seal_rejects_empty_and_huge() -> None:
    kr = keyring(1)
    with pytest.raises(ValueError, match="vazio"):
        kr.seal("", org_id=ORG, secret_id=SID, kind="k")
    with pytest.raises(ValueError, match="grande"):
        kr.seal("x" * 20000, org_id=ORG, secret_id=SID, kind="k")


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "nenhuma chave"),
        ("abc", "formato"),
        ("0:" + generate_master_key(), "começa em 1"),
        ("1:não-base64!", "base64"),
        ("1:" + base64.b64encode(b"curta").decode(), "32 bytes"),
        (f"1:{generate_master_key()},1:{generate_master_key()}", "repetida"),
    ],
)
def test_parse_master_keys_rejects_bad_input(value: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_master_keys(value)


def test_active_version_must_exist() -> None:
    with pytest.raises(ValueError, match="versão ativa"):
        keyring(1, 2, active=3)
    assert keyring(1, 2, active=1).active_version == 1
