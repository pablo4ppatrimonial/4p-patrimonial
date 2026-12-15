from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from sdr_voice import dial, dialing, trunk
from sdr_voice.config import VoiceSettings


def _settings(**values) -> VoiceSettings:
    base = {
        "livekit_url": "wss://exemplo.livekit.cloud",
        "livekit_api_key": "k",
        "livekit_api_secret": "s",
        "livekit_sip_outbound_trunk_id": "ST_x",
        "voice_test_allowed_numbers": "+5511987654321",
    }
    return VoiceSettings(_env_file=None, **{**base, **values})


def test_dial_recusa_numero_fora_da_lista_antes_de_chamar_o_livekit(monkeypatch, capsys):
    monkeypatch.setattr(dial, "get_settings", lambda: _settings())

    def explode(*args, **kwargs):
        raise AssertionError("não deveria chamar o LiveKit")

    monkeypatch.setattr(dial.api, "LiveKitAPI", explode)
    assert dial.main(["+5511912345678"]) == 2
    err = capsys.readouterr().err
    assert "VOICE_TEST_ALLOWED_NUMBERS" in err
    assert "+5511912345678" not in err


def test_dial_sem_livekit_configurado(monkeypatch, capsys):
    monkeypatch.setattr(dial, "get_settings", lambda: VoiceSettings(_env_file=None))
    assert dial.main(["+5511987654321"]) == 2
    assert "LIVEKIT_URL" in capsys.readouterr().err


def test_tronco_monta_pedido_para_o_brasil():
    request = trunk.build_trunk_request(
        _settings(
            sip_trunk_address="meu-tronco.pstn.twilio.com",
            sip_trunk_number="(11) 3000-0000",
            sip_trunk_username="usuario",
            sip_trunk_password="senha",
        )
    )
    assert request.trunk.address == "meu-tronco.pstn.twilio.com"
    assert list(request.trunk.numbers) == ["+551130000000"]
    assert request.trunk.destination_country == "BR"
    assert request.trunk.auth_username == "usuario"


@pytest.mark.parametrize("address", ["sip:meu.pstn.twilio.com", "https://x.com", "x.com/a", " "])
def test_tronco_recusa_endereco_que_nao_e_host(address):
    with pytest.raises(ValueError, match="SIP_TRUNK_ADDRESS"):
        trunk.build_trunk_request(
            _settings(
                sip_trunk_address=address,
                sip_trunk_number="+551130000000",
                sip_trunk_username="u",
                sip_trunk_password="p",
            )
        )


def test_dial_fora_do_horario_nao_chama_o_livekit(monkeypatch, capsys):
    night = datetime(2026, 12, 15, 22, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
    monkeypatch.setattr(dial, "get_settings", lambda: _settings())
    monkeypatch.setattr(dial, "ensure_compliant", lambda t: dialing.ensure_compliant(t, night))

    def explode(*args, **kwargs):
        raise AssertionError("não deveria chamar o LiveKit")

    monkeypatch.setattr(dial.api, "LiveKitAPI", explode)
    assert dial.main(["+5511987654321"]) == 2
    assert "fora da janela" in capsys.readouterr().err
