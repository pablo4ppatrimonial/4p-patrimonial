"""Regras do discador da Fase 2, sem I/O.

Ninguém liga para um número fora da lista autorizada. A regra é conferida em dois
lugares: no comando que pede a ligação e de novo no worker que disca, para que um
job criado por outro caminho não fure a trava.
"""

import json
import secrets
from dataclasses import dataclass

from livekit import api

from sdr_core.phone import InvalidPhoneError, normalize_phone
from sdr_voice.config import VoiceSettings, mask_phone

METADATA_VERSION = 1


class DialNotAllowedError(ValueError):
    """O número não pode receber ligação nesta fase."""


@dataclass(frozen=True, slots=True)
class CallTarget:
    phone_e164: str
    call_ref: str

    @property
    def room_name(self) -> str:
        return f"call-{self.call_ref}"

    @property
    def participant_identity(self) -> str:
        return f"sip-{self.call_ref}"

    @property
    def masked_phone(self) -> str:
        return mask_phone(self.phone_e164)


def authorize(raw_phone: str, settings: VoiceSettings, call_ref: str | None = None) -> CallTarget:
    """Normaliza o número e confere a lista autorizada. Levanta DialNotAllowedError."""
    try:
        phone = normalize_phone(raw_phone).e164
    except InvalidPhoneError as exc:
        raise DialNotAllowedError(f"telefone inválido ({mask_phone(raw_phone)})") from exc
    if not settings.voice_test_allowed_numbers:
        raise DialNotAllowedError(
            "nenhum número autorizado: defina VOICE_TEST_ALLOWED_NUMBERS com os telefones do time"
        )
    if phone not in settings.voice_test_allowed_numbers:
        raise DialNotAllowedError(
            f"{mask_phone(phone)} não está em VOICE_TEST_ALLOWED_NUMBERS; "
            "na Fase 2 só os telefones do time podem receber ligação"
        )
    return CallTarget(phone_e164=phone, call_ref=call_ref or secrets.token_hex(6))


def encode_metadata(target: CallTarget) -> str:
    return json.dumps(
        {"v": METADATA_VERSION, "phone": target.phone_e164, "call_ref": target.call_ref}
    )


def decode_metadata(raw: str, settings: VoiceSettings) -> CallTarget:
    """Lê o metadata do job e confere de novo a lista autorizada."""
    try:
        data = json.loads(raw or "")
    except json.JSONDecodeError as exc:
        raise DialNotAllowedError("metadata do job não é JSON") from exc
    if not isinstance(data, dict) or data.get("v") != METADATA_VERSION:
        raise DialNotAllowedError("metadata do job em formato desconhecido")
    phone, call_ref = data.get("phone"), data.get("call_ref")
    if not isinstance(phone, str) or not isinstance(call_ref, str) or not call_ref.isalnum():
        raise DialNotAllowedError("metadata do job sem telefone ou referência válidos")
    return authorize(phone, settings, call_ref=call_ref)


def build_sip_request(
    target: CallTarget, settings: VoiceSettings
) -> api.CreateSIPParticipantRequest:
    """Pedido de discagem: espera atender, com limite de toque e de duração."""
    request = api.CreateSIPParticipantRequest(
        sip_trunk_id=settings.livekit_sip_outbound_trunk_id or "",
        sip_call_to=target.phone_e164,
        room_name=target.room_name,
        participant_identity=target.participant_identity,
        participant_name="Lead",
        wait_until_answered=True,
        play_dialtone=False,
    )
    request.ringing_timeout.seconds = settings.voice_ringing_timeout_seconds
    request.max_call_duration.seconds = settings.voice_max_call_seconds
    return request


def build_dispatch_request(
    target: CallTarget, settings: VoiceSettings
) -> api.CreateAgentDispatchRequest:
    return api.CreateAgentDispatchRequest(
        agent_name=settings.voice_agent_name,
        room=target.room_name,
        metadata=encode_metadata(target),
    )
