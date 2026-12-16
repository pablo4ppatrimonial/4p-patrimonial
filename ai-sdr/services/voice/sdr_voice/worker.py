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

import asyncio
import contextlib
import logging
from collections.abc import Callable

from google.protobuf.duration_pb2 import Duration
from livekit import api
from livekit.agents import (
    AMD,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    room_io,
)
from livekit.agents.voice.events import (
    CloseEvent,
    ConversationItemAddedEvent,
    UserInputTranscribedEvent,
    UserStateChangedEvent,
)
from livekit.plugins import cartesia, deepgram, elevenlabs, silero
from livekit.protocol.sip import SIPTransferStatus

from sdr_voice.call_flow import (
    CallAgent,
    CallControl,
    SilenceMonitor,
    TransferResult,
    amd_outcome,
    silence_handler,
)
from sdr_voice.claude_llm import VoiceClaudeLLM
from sdr_voice.config import VoiceSettings, get_settings
from sdr_voice.dialing import (
    CallTarget,
    DialNotAllowedError,
    build_sip_request,
    decode_metadata,
    ensure_compliant,
)
from sdr_voice.prompts import OPENING, SILENCE_PROMPT, TEST_INSTRUCTIONS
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
        turn_handling={
            "turn_detection": settings.voice_turn_detection,
            "interruption": {
                "enabled": True,
                "mode": settings.voice_interruption_mode,
                "min_duration": settings.voice_interruption_min_seconds,
            },
        },
        user_away_timeout=settings.voice_silence_seconds,
    )


class LiveKitCallIO:
    """Implementa call_flow.CallIO com a sessão e a sala do LiveKit."""

    def __init__(self, ctx: JobContext, target: CallTarget, settings: VoiceSettings) -> None:
        self._ctx = ctx
        self._target = target
        self._settings = settings
        self.session: AgentSession | None = None

    async def say(self, text: str) -> None:
        assert self.session is not None
        await self.session.say(text, allow_interruptions=False).wait_for_playout()

    def interrupt(self) -> None:
        if self.session is not None:
            self.session.interrupt(force=True)

    async def hang_up(self) -> None:
        # Apagar a sala derruba o participante SIP: a operadora encerra a chamada.
        await self._ctx.delete_room()

    async def transfer(self, target_e164: str) -> TransferResult:
        request = api.TransferSIPParticipantRequest(
            participant_identity=self._target.participant_identity,
            room_name=self._ctx.room.name,
            transfer_to=f"tel:{target_e164}",
            play_dialtone=True,
            ringing_timeout=Duration(seconds=self._settings.voice_transfer_ringing_seconds),
        )
        try:
            response = await self._ctx.api.sip.transfer_sip_participant(request)
        except api.SipCallError as exc:
            return TransferResult(ok=False, detail=f"SIP {exc.sip_status_code} {exc.sip_status}")
        except api.TwirpError as exc:
            return TransferResult(ok=False, detail=f"{exc.code}: {exc.message}")
        if response.status == SIPTransferStatus.STS_TRANSFER_SUCCESSFUL:
            return TransferResult(ok=True)
        return TransferResult(
            ok=False,
            detail=f"status {SIPTransferStatus.Name(response.status)} motivo {response.reason}",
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


def build_agent(settings: VoiceSettings, control: CallControl) -> tuple[CallAgent, str]:
    """Agente da ligação e a abertura fixa. Com roteiro SPIN, usa o SpinAgent."""
    if settings.voice_spin_script_file is None:
        return CallAgent(instructions=TEST_INSTRUCTIONS, control=control), OPENING
    assert settings.voice_company_name is not None
    script = load_script(settings.voice_spin_script_file)
    agent = SpinAgent(
        script,
        agent_name=settings.voice_agent_display_name,
        company_name=settings.voice_company_name,
        control=control,
    )
    return agent, opening(settings.voice_agent_display_name, settings.voice_company_name)


def _on_user_state(ev: UserStateChangedEvent, handle: Callable[[str], None]) -> None:
    handle(ev.new_state)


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

    io = LiveKitCallIO(ctx, target, settings)
    control = CallControl(
        io, call_ref=target.call_ref, transfer_target=settings.voice_transfer_number
    )
    agent, opening_text = build_agent(settings, control)
    session = build_session(settings, vad=ctx.proc.userdata["vad"])
    io.session = session
    session.on("conversation_item_added", lambda ev: _log_turn(target, ev))

    # Opt-out falado e caixa postal: o detector confere toda fala final do lead.
    def _on_transcript(ev: UserInputTranscribedEvent) -> None:
        control.on_user_transcript(ev.transcript, is_final=ev.is_final)

    session.on("user_input_transcribed", _on_transcript)

    def _prompt_silence() -> None:
        session.say(SILENCE_PROMPT, allow_interruptions=True)
        # Volta a contar o silêncio depois do aviso; se continuar, encerra.
        session.reset_away_timer()

    on_state = silence_handler(
        SilenceMonitor(settings.voice_silence_max_prompts), control, _prompt_silence
    )
    session.on("user_state_changed", lambda ev: _on_user_state(ev, on_state))

    amd_category: list[str] = []
    answered: list[bool] = []

    def _on_close(ev: CloseEvent) -> None:
        logger.info(
            "sessão encerrada",
            extra={
                "call_ref": target.call_ref,
                "reason": str(ev.reason),
                # Sem atendimento, o fim não foi do lead: a discagem falhou.
                "end_reason": control.end_reason
                or ("lead_desligou" if answered else "nao_atendida"),
                "opt_out": control.opt_out_source is not None,
                "amd": amd_category[0] if amd_category else None,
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

    # A sessão sobe antes de discar (ela espera o participante SIP entrar na sala) e o
    # AMD precisa estar ativo antes da discagem para ouvir desde o atendimento.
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

    async with contextlib.AsyncExitStack() as stack:
        amd: AMD | None = None
        if settings.voice_amd_enabled:
            # Sem trava de resposta: o AMD só classifica; a abertura (IA) toca normalmente.
            # llm=None e stt=None: usa o Claude e o Deepgram da sessão, sem outro provedor.
            amd = await stack.enter_async_context(
                AMD(
                    session,
                    llm=None,
                    stt=None,
                    participant_identity=target.participant_identity,
                    wait_until_answered=True,
                    gate_replies=False,
                    timeout=settings.voice_amd_timeout_seconds,
                )
            )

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
        answered.append(True)
        # A identificação como IA é fixa e não pode ser interrompida.
        session.say(opening_text, allow_interruptions=False)

        if amd is None:
            # Sem AMD, o detector de frases fica ativo pelo mesmo tempo de triagem.
            await asyncio.sleep(settings.voice_amd_timeout_seconds)
            control.close_screening()
            return
        try:
            result = await amd.execute()
        except Exception:
            # Falha do AMD não derruba a ligação: segue como se fosse uma pessoa.
            logger.exception("amd falhou", extra={"call_ref": target.call_ref})
            control.close_screening()
            return

    category = result.category.value
    amd_category.append(category)
    logger.info(
        "amd",
        extra={
            "call_ref": target.call_ref,
            "category": category,
            "amd_reason": result.reason.value,
        },
    )
    reason = amd_outcome(category)
    if reason is not None and not control.ended:
        await control.machine_detected(reason)
    control.close_screening()
