import pytest
from pydantic import ValidationError

from sdr_voice.config import MissingSettingsError, VoiceSettings, mask_phone


def make(**values) -> VoiceSettings:
    return VoiceSettings(_env_file=None, **values)


def test_lista_autorizada_normaliza_e_remove_duplicados():
    settings = make(voice_test_allowed_numbers="(11) 98765-4321, +55 11 98765-4321,5511912345678")
    assert settings.voice_test_allowed_numbers == ["+5511912345678", "+5511987654321"]


def test_lista_autorizada_vazia_por_padrao():
    assert make().voice_test_allowed_numbers == []


def test_numero_invalido_na_lista_falha_sem_expor_o_numero():
    with pytest.raises(ValidationError) as info:
        make(voice_test_allowed_numbers="+5511987654321,123456789012")
    message = str(info.value)
    assert "VOICE_TEST_ALLOWED_NUMBERS" in message
    assert "123456789012" not in message


def test_texto_vazio_vale_como_ausente():
    settings = make(livekit_url="", cartesia_voice_id="")
    assert settings.livekit_url is None
    assert settings.cartesia_voice_id is None


def test_worker_lista_o_que_falta_conforme_o_tts():
    with pytest.raises(MissingSettingsError) as info:
        make(voice_tts_provider="elevenlabs").require_worker()
    assert "ELEVEN_API_KEY" in info.value.names
    assert "ELEVENLABS_VOICE_ID" in info.value.names
    assert "CARTESIA_API_KEY" not in info.value.names


def test_worker_completo_passa():
    make(
        livekit_url="wss://exemplo.livekit.cloud",
        livekit_api_key="k",
        livekit_api_secret="s",
        livekit_sip_outbound_trunk_id="ST_x",
        deepgram_api_key="d",
        anthropic_api_key="a",
        cartesia_api_key="c",
        cartesia_voice_id="voz",
    ).require_worker()


def test_chaves_nao_aparecem_na_representacao():
    settings = make(anthropic_api_key="segredo-anthropic", sip_trunk_password="senha-tronco")
    text = repr(settings) + str(settings.model_dump())
    assert "segredo-anthropic" not in text
    assert "senha-tronco" not in text


def test_mascara_de_telefone():
    assert mask_phone("+5511987654321") == "+5511*******21"
    assert "98765" not in mask_phone("+5511987654321")
    assert mask_phone("123") == "***"


def test_numero_de_transferencia_e_normalizado_e_validado() -> None:
    from pydantic import ValidationError

    from sdr_voice.config import VoiceSettings

    settings = VoiceSettings(_env_file=None, voice_transfer_number="(11) 91234-5678")
    assert settings.voice_transfer_number == "+5511912345678"
    assert VoiceSettings(_env_file=None, voice_transfer_number="").voice_transfer_number is None
    with pytest.raises(ValidationError, match="Brasil"):
        VoiceSettings(_env_file=None, voice_transfer_number="+14155550123")
    with pytest.raises(ValidationError) as exc:
        VoiceSettings(_env_file=None, voice_transfer_number="11 1234")
    assert "1234" not in str(exc.value).replace("+111**34", "")
