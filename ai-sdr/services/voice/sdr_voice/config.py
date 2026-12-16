"""Configuração do agente de voz lida de variáveis de ambiente (ver docs/env.md e docs/voz.md)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from sdr_core.phone import InvalidPhoneError, normalize_phone


class MissingSettingsError(RuntimeError):
    """Faltam variáveis de ambiente para a operação pedida."""

    def __init__(self, names: list[str]) -> None:
        self.names = names
        super().__init__("variáveis de ambiente ausentes: " + ", ".join(names))


class VoiceSettings(BaseSettings):
    # hide_input_in_errors: um erro de validação não pode ecoar telefones nem chaves.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Servidor de mídia (LiveKit Cloud ou self-hosted).
    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: SecretStr | None = None
    # Tronco SIP de saída criado com `python -m sdr_voice.trunk create`.
    livekit_sip_outbound_trunk_id: str | None = None

    # Nome do agente para despacho explícito: o worker só atende jobs com este nome.
    voice_agent_name: str = "ai-sdr-voice"

    # Fase 2: só estes números podem receber ligação (telefones do próprio time).
    # Lista vazia = nenhuma ligação sai. Cada item é normalizado para E.164.
    voice_test_allowed_numbers: Annotated[list[str], NoDecode] = Field(default_factory=list)

    voice_ringing_timeout_seconds: int = Field(default=30, ge=10, le=80)
    voice_max_call_seconds: int = Field(default=300, ge=30, le=1800)

    # Silêncio: após N segundos sem ninguém falar, o agente pergunta se a pessoa ainda
    # está ouvindo; depois de VOICE_SILENCE_MAX_PROMPTS avisos sem resposta, desliga.
    voice_silence_seconds: float = Field(default=8.0, ge=3, le=30)
    voice_silence_max_prompts: int = Field(default=1, ge=0, le=3)

    # Interrupção (barge-in): "vad" detecta fala local (Silero); "adaptive" usa o modelo
    # do LiveKit Cloud que ignora "uhum" e ruídos. Fala mínima para contar como interrupção.
    voice_interruption_mode: Literal["vad", "adaptive"] = "vad"
    voice_interruption_min_seconds: float = Field(default=0.5, ge=0.2, le=2.0)

    # Caixa postal (AMD do LiveKit, com o LLM e o STT da própria sessão: sem custo de
    # outro provedor). Ao detectar máquina, desliga sem deixar recado.
    voice_amd_enabled: bool = True
    # Até quando a triagem fica aberta, a partir do atendimento.
    voice_amd_timeout_seconds: float = Field(default=20.0, ge=5, le=60)

    # Transferência para humano (SIP REFER). Vazio = o agente não transfere.
    voice_transfer_number: str | None = None
    voice_transfer_ringing_seconds: int = Field(default=25, ge=10, le=60)

    # Detecção de fim de turno: "vad" (Silero, local), "stt" (endpointing do Deepgram).
    voice_turn_detection: Literal["vad", "stt"] = "vad"

    # Roteiro SPIN (etapa 2.4): JSON exportado de GET /orgs/{org}/spin-scripts/{id}.
    # Sem arquivo, o worker usa o agente de teste da etapa 2.1.
    voice_spin_script_file: str | None = None
    # Como o agente se apresenta. Ele sempre diz que é uma inteligência artificial.
    voice_agent_display_name: str = Field(
        default="a assistente virtual", min_length=1, max_length=60
    )
    # Empresa em nome de quem o agente liga; obrigatória com roteiro.
    voice_company_name: str | None = Field(default=None, max_length=120)

    # STT
    deepgram_api_key: SecretStr | None = None
    deepgram_model: str = "nova-3"
    deepgram_language: str = "pt-BR"

    # LLM da conversa
    anthropic_api_key: SecretStr | None = None
    voice_llm_model: str = "claude-haiku-5-5"
    voice_llm_effort: Literal["low", "medium", "high"] = "low"
    voice_llm_max_tokens: int = Field(default=300, ge=50, le=2000)

    # TTS
    voice_tts_provider: Literal["cartesia", "elevenlabs"] = "cartesia"
    cartesia_api_key: SecretStr | None = None
    cartesia_model: str = "sonic-3"
    cartesia_voice_id: str | None = None
    eleven_api_key: SecretStr | None = None
    elevenlabs_model: str = "eleven_flash_v2_5"
    elevenlabs_voice_id: str | None = None

    # Credenciais do tronco SIP na operadora (usadas só por `sdr_voice.trunk`).
    sip_trunk_address: str | None = None
    # Número de origem (caller ID) comprado na operadora, em E.164. Tem de ser da conta.
    sip_trunk_number: str | None = None
    sip_trunk_username: str | None = None
    sip_trunk_password: SecretStr | None = None

    @field_validator("voice_test_allowed_numbers", mode="before")
    @classmethod
    def _parse_numbers(cls, value: object) -> object:
        if isinstance(value, str):
            items = [item.strip() for item in value.split(",") if item.strip()]
        elif isinstance(value, list):
            items = [str(item).strip() for item in value if str(item).strip()]
        else:
            return value
        normalized: list[str] = []
        for item in items:
            try:
                normalized.append(normalize_phone(item).e164)
            except InvalidPhoneError as exc:
                # Não ecoa o número inteiro no erro: é dado pessoal.
                raise ValueError(
                    f"VOICE_TEST_ALLOWED_NUMBERS tem um número inválido ({mask_phone(item)})"
                ) from exc
        return sorted(set(normalized))

    @field_validator(
        "livekit_url",
        "livekit_api_key",
        "livekit_api_secret",
        "livekit_sip_outbound_trunk_id",
        "deepgram_api_key",
        "anthropic_api_key",
        "cartesia_api_key",
        "cartesia_voice_id",
        "eleven_api_key",
        "elevenlabs_voice_id",
        "sip_trunk_address",
        "sip_trunk_number",
        "sip_trunk_username",
        "sip_trunk_password",
        "voice_spin_script_file",
        "voice_company_name",
        "voice_transfer_number",
        mode="before",
    )
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("voice_transfer_number")
    @classmethod
    def _parse_transfer(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            phone = normalize_phone(value)
        except InvalidPhoneError as exc:
            raise ValueError(f"VOICE_TRANSFER_NUMBER é inválido ({mask_phone(value)})") from exc
        if not phone.e164.startswith("+55"):
            raise ValueError("VOICE_TRANSFER_NUMBER deve ser um número do Brasil")
        return phone.e164

    def _missing(self, names: list[str]) -> list[str]:
        return [name.upper() for name in names if getattr(self, name) is None]

    def require_livekit(self) -> None:
        missing = self._missing(["livekit_url", "livekit_api_key", "livekit_api_secret"])
        if missing:
            raise MissingSettingsError(missing)

    def require_dialing(self) -> None:
        """O que o discador e o worker precisam para originar uma ligação."""
        missing = self._missing(
            [
                "livekit_url",
                "livekit_api_key",
                "livekit_api_secret",
                "livekit_sip_outbound_trunk_id",
            ]
        )
        if missing:
            raise MissingSettingsError(missing)

    def require_worker(self) -> None:
        """Tudo que o worker precisa. Falha na inicialização, não no meio da ligação."""
        names = [
            "livekit_url",
            "livekit_api_key",
            "livekit_api_secret",
            "livekit_sip_outbound_trunk_id",
            "deepgram_api_key",
            "anthropic_api_key",
        ]
        if self.voice_tts_provider == "cartesia":
            names += ["cartesia_api_key", "cartesia_voice_id"]
        else:
            names += ["eleven_api_key", "elevenlabs_voice_id"]
        if self.voice_spin_script_file is not None:
            names.append("voice_company_name")
        missing = self._missing(names)
        if missing:
            raise MissingSettingsError(missing)

    def require_trunk(self) -> None:
        missing = self._missing(
            [
                "livekit_url",
                "livekit_api_key",
                "livekit_api_secret",
                "sip_trunk_address",
                "sip_trunk_number",
                "sip_trunk_username",
                "sip_trunk_password",
            ]
        )
        if missing:
            raise MissingSettingsError(missing)


def mask_phone(raw: str) -> str:
    """Mascara um telefone para logs: mantém o início e os 2 últimos dígitos."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) <= 6:
        return "*" * len(digits)
    return f"+{digits[:4]}{'*' * (len(digits) - 6)}{digits[-2:]}"


@lru_cache
def get_settings() -> VoiceSettings:
    return VoiceSettings()
