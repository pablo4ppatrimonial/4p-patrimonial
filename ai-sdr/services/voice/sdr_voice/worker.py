"""Worker do agente de voz (LiveKit Agents).

Fluxo de uma ligação de teste (etapa 2.1):

1. `python -m sdr_voice.dial <telefone>` cria um job para este agente numa sala nova,
   com o telefone no metadata.
2. O worker recebe o job, confere de novo a lista autorizada e disca pelo tronco SIP.
3. Quando a pessoa atende, o agente fala a abertura fixa (identifica-se como IA) e
   conversa em cascata: Deepgram (fala para texto), Claude (resposta) e Cartesia ou
   ElevenLabs (texto para fala). Com VOICE_SPIN_SCRIPT_FILE, segue o roteiro SPIN e
   registra a cobertura de cada etapa (sdr_voice.spin_agent).
4. Quando a pessoa desliga, ou o limite de duração estoura, a sala é apagada.

Rodar: `python -m livekit.agents start services/voice/sdr_voice/worker.py`
(ou `make voice-worker`). Nada de áudio ou transcrição é enviado à gravação do
LiveKit Cloud: `record=False`.
"""

import logging

from livekit import api
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    room_io,
)
from livekit.agents.voice.events import CloseEvent, ConversationItemAddedEvent
from livekit.plugins import cartesia, deepgram, elevenlabs, silero

from sdr_voice.claude_llm import VoiceClaudeLLM
from sdr_voice.config import VoiceSettings, get_settings
from sdr_voice.dialing import (
    CallTarget,
    DialNotAllowedError,
    build_sip_request,
    decode_metadata,
    ensure_compliant,
)
from sdr_voice.prompts import OPENING, TEST_INSTRUCTIONS
from sdr_voice.spin_agent import SpinAgent, load_script, opening

logger = logging.getLogger("sdr_voice")

# Métricas por turno publicadas pelo LiveKit (segundos). Viram a base do spike 2.2.
TURN_METRICS = (
    "end_of_turn_delay",
    "transcription_delay",
    "llm_node_ttft",
    "tts_node_ttfb",
    "playback_latency",
)


def build_tts(settings: VoiceSettings):
    if settings.voice_tts_provider == "cartesia":
        assert settings.cartesia_api_key is not None and settings.cartesia_voice_id
        return cartesia.TTS(
            api_key=settings.cartesia_api_key.get_secret_value(),
            model=settings.cartesia_model,
            language="pt",
            voice=settings.cartesia_voice_id,
        )
    assert settings.eleven_api_key is not None and settings.elevenlabs_voice_id
    return elevenlabs.TTS(
        api_key=settings.eleven_api_key.get_secret_value(),
        model=settings.elevenlabs_model,
        voice_id=settings.elevenlabs_voice_id,
        language="pt",
    )


def build_session(settings: VoiceSettings, vad) -> AgentSession:
    assert settings.deepgram_api_key is not None and settings.anthropic_api_key is not None
    return AgentSession(
        stt=deepgram.STT(
            api_key=settings.deepgram_api_key.get_secret_value(),
            model=settings.deepgram_model,
            language=settings.deepgram_language,
        ),
        llm=VoiceClaudeLLM(
            api_key=settings.anthropic_api_key.get_secret_value(),
            model=settings.voice_llm_model,
            effort=settings.voice_llm_effort,
            max_tokens=settings.voice_llm_max_tokens,
            caching="ephemeral",
        ),
        tts=build_tts(settings),
        vad=vad,
        turn_handling={"turn_detection": settings.voice_turn_detection},
    )


def _log_turn(target: CallTarget, event: ConversationItemAddedEvent) -> None:
    item = event.item
    metrics = getattr(item, "metrics", None) or {}
    values = {name: round(metrics[name], 3) for name in TURN_METRICS if name in metrics}
    if values:
        logger.info(
            "turno",
            extra={"call_ref": target.call_ref, "role": getattr(item, "role", None), **values},
        )


def build_agent(settings: VoiceSettings) -> tuple[Agent, str]:
    """Agente da ligação e a abertura fixa. Com roteiro SPIN, usa o SpinAgent."""
    if settings.voice_spin_script_file is None:
        return Agent(instructions=TEST_INSTRUCTIONS), OPENING
    assert settings.voice_company_name is not None
    script = load_script(settings.voice_spin_script_file)
    agent = SpinAgent(
        script,
        agent_name=settings.voice_agent_display_name,
        company_name=settings.voice_company_name,
    )
    return agent, opening(settings.voice_agent_display_name, settings.voice_company_name)


def prewarm(proc: JobProcess) -> None:
    settings = get_settings()
    settings.require_worker()
    if settings.voice_spin_script_file is not None:
        # Roteiro inválido derruba o worker na partida, não no meio de uma ligação.
        load_script(settings.voice_spin_script_file)
    # Telefonia chega em 8 kHz; o VAD reamostra. Carregar uma vez por processo
    # evita atraso no começo de cada ligação.
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session(agent_name=get_settings().voice_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    try:
        target = decode_metadata(ctx.job.metadata, settings)
        # Confere de novo na hora de discar: o job pode ter ficado na fila.
        ensure_compliant(target)
    except DialNotAllowedError as exc:
        logger.error("ligação recusada antes de discar", extra={"motivo": str(exc)})
        ctx.shutdown(reason="dial-not-allowed")
        return

    ctx.log_context_fields = {"call_ref": target.call_ref}
    await ctx.connect()

    agent, opening_text = build_agent(settings)
    session = build_session(settings, vad=ctx.proc.userdata["vad"])
    session.on("conversation_item_added", lambda ev: _log_turn(target, ev))

    def _on_close(ev: CloseEvent) -> None:
        logger.info(
            "sessão encerrada",
            extra={
                "call_ref": target.call_ref,
                "reason": str(ev.reason),
                "error": repr(ev.error) if ev.error else None,
            },
        )
        if isinstance(agent, SpinAgent):
            # Cobertura SPIN no formato de sdr.call_analyses.spin (gravada na Fase 3).
            logger.info(
                "cobertura spin",
                extra={"call_ref": target.call_ref, "spin": agent.tracker.summary()},
            )

    session.on("close", _on_close)

    logger.info("discando", extra={"call_ref": target.call_ref, "to": target.masked_phone})
    try:
        await ctx.api.sip.create_sip_participant(build_sip_request(target, settings))
    except api.SipCallError as exc:
        # Ocupado, não atendeu, número inexistente: registra o código SIP real.
        logger.warning(
            "ligação não completada",
            extra={
                "call_ref": target.call_ref,
                "sip_status_code": exc.sip_status_code,
                "sip_status": exc.sip_status,
            },
        )
        ctx.shutdown(reason="sip-call-failed")
        return
    except api.TwirpError as exc:
        logger.error(
            "erro do LiveKit ao discar",
            extra={"call_ref": target.call_ref, "code": exc.code, "detail": exc.message},
        )
        ctx.shutdown(reason="sip-request-failed")
        return

    logger.info("atendida", extra={"call_ref": target.call_ref})
    await session.start(
        agent=agent,
        room=ctx.room,
        room_options=room_io.RoomOptions(
            participant_identity=target.participant_identity,
            close_on_disconnect=True,
            delete_room_on_close=True,
        ),
        record=False,
    )
    # A identificação como IA é fixa e não pode ser interrompida.
    session.say(opening_text, allow_interruptions=False)
