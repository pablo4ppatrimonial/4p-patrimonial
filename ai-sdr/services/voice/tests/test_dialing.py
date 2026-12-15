import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from sdr_voice.config import VoiceSettings
from sdr_voice.dialing import (
    DialNotAllowedError,
    authorize,
    build_dispatch_request,
    build_sip_request,
    decode_metadata,
    encode_metadata,
    ensure_compliant,
)

TEAM_PHONE = "+5511987654321"
OTHER_PHONE = "+5511912345678"


@pytest.fixture
def settings() -> VoiceSettings:
    return VoiceSettings(
        _env_file=None,
        voice_test_allowed_numbers=TEAM_PHONE,
        livekit_sip_outbound_trunk_id="ST_teste",
        voice_ringing_timeout_seconds=25,
        voice_max_call_seconds=240,
    )


def test_autoriza_numero_da_lista_em_qualquer_formato(settings):
    target = authorize("(11) 98765-4321", settings)
    assert target.phone_e164 == TEAM_PHONE
    assert target.call_ref.isalnum()
    assert target.room_name == f"call-{target.call_ref}"


def test_recusa_numero_fora_da_lista_sem_expor_o_numero(settings):
    with pytest.raises(DialNotAllowedError) as info:
        authorize(OTHER_PHONE, settings)
    assert OTHER_PHONE not in str(info.value)
    assert "VOICE_TEST_ALLOWED_NUMBERS" in str(info.value)


def test_lista_vazia_nao_liga_para_ninguem():
    with pytest.raises(DialNotAllowedError, match="nenhum número autorizado"):
        authorize(TEAM_PHONE, VoiceSettings(_env_file=None))


def test_recusa_telefone_invalido(settings):
    with pytest.raises(DialNotAllowedError, match="telefone inválido"):
        authorize("abc", settings)


def test_metadata_ida_e_volta(settings):
    target = authorize(TEAM_PHONE, settings)
    again = decode_metadata(encode_metadata(target), settings)
    assert again == target


def test_worker_confere_a_lista_de_novo(settings):
    # Um job criado por outro caminho, com número fora da lista, não disca.
    raw = json.dumps({"v": 1, "phone": OTHER_PHONE, "call_ref": "abc123"})
    with pytest.raises(DialNotAllowedError):
        decode_metadata(raw, settings)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "não é json",
        json.dumps([1, 2]),
        json.dumps({"v": 2, "phone": TEAM_PHONE, "call_ref": "abc"}),
        json.dumps({"v": 1, "phone": TEAM_PHONE}),
        json.dumps({"v": 1, "phone": TEAM_PHONE, "call_ref": "../x"}),
    ],
)
def test_metadata_invalido_e_recusado(settings, raw):
    with pytest.raises(DialNotAllowedError):
        decode_metadata(raw, settings)


def test_pedido_sip_espera_atender_e_tem_limites(settings):
    target = authorize(TEAM_PHONE, settings)
    request = build_sip_request(target, settings)
    assert request.sip_trunk_id == "ST_teste"
    assert request.sip_call_to == TEAM_PHONE
    assert request.room_name == target.room_name
    assert request.participant_identity == target.participant_identity
    assert request.wait_until_answered is True
    assert request.ringing_timeout.seconds == 25
    assert request.max_call_duration.seconds == 240


def test_pedido_de_despacho_usa_o_nome_do_agente(settings):
    target = authorize(TEAM_PHONE, settings)
    request = build_dispatch_request(target, settings)
    assert request.agent_name == "ai-sdr-voice"
    assert request.room == target.room_name
    assert decode_metadata(request.metadata, settings) == target


# --- compliance da ligação de teste -------------------------------------------------

SP = ZoneInfo("America/Sao_Paulo")


def test_ligacao_de_teste_em_horario_permitido(settings):
    target = authorize(TEAM_PHONE, settings)
    ensure_compliant(target, datetime(2026, 12, 15, 10, 0, tzinfo=SP))


def test_ligacao_de_teste_a_noite_e_bloqueada_com_proximo_horario(settings):
    target = authorize(TEAM_PHONE, settings)
    with pytest.raises(DialNotAllowedError) as info:
        ensure_compliant(target, datetime(2026, 12, 15, 21, 30, tzinfo=SP))
    assert "fora da janela" in str(info.value)
    assert "16/12 09:00" in str(info.value)


def test_ligacao_de_teste_em_feriado_e_bloqueada(settings):
    target = authorize(TEAM_PHONE, settings)
    with pytest.raises(DialNotAllowedError, match="Natal"):
        ensure_compliant(target, datetime(2026, 12, 25, 10, 0, tzinfo=SP))
