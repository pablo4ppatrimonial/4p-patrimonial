"""Controle da ligação (etapa 2.3): encerramento, opt-out falado e silêncio.

- Encerrar: o LLM chama `encerrar_ligacao` com o motivo e a despedida. A despedida é
  falada sem poder ser interrompida e então a sala é apagada (o SIP desliga).
- Opt-out: o LLM chama `registrar_opt_out`, e além disso um detector em código confere
  cada fala final do lead (`detect_opt_out`). Qualquer um dos dois basta: a frase de
  confirmação é fixa e a ligação termina. O pedido vai para o log como evento
  `opt-out`; a gravação na lista de bloqueio do banco entra com a fila de discagem
  (Fase 3), quando a ligação passa a estar ligada a um lead.
- Silêncio: depois de VOICE_SILENCE_SECONDS sem ninguém falar, o agente pergunta se a
  pessoa ainda está ouvindo; se o silêncio continuar após VOICE_SILENCE_MAX_PROMPTS
  avisos, despede-se e desliga.
- Caixa postal (etapa 2.5): enquanto a triagem do atendimento está aberta, o AMD do
  LiveKit e um detector de frases em código ("caixa postal", "deixe sua mensagem")
  podem encerrar a ligação sem deixar recado.
- Transferência (etapa 2.5): com VOICE_TRANSFER_NUMBER, o LLM pode chamar
  `transferir_para_humano`; o agente avisa e a ligação é transferida por SIP REFER.
  Se a transferência falhar, o agente diz isso ao lead e a conversa continua.
"""

import asyncio
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from livekit.agents import Agent
from livekit.agents.llm import Tool, ToolResult, function_tool

from sdr_voice.prompts import (
    CALL_RULES,
    GOODBYE,
    NO_TRANSFER_RULE,
    OPT_OUT_CONFIRMATION,
    SILENCE_GOODBYE,
    TRANSFER_ANNOUNCEMENT,
    TRANSFER_FAILED,
    TRANSFER_RULE,
)

logger = logging.getLogger("sdr_voice")

END_TOOL = "encerrar_ligacao"
OPT_OUT_TOOL = "registrar_opt_out"
TRANSFER_TOOL = "transferir_para_humano"
TRANSFER_REASONS = ("pediu_humano", "lead_quente", "duvida_especifica", "outro")
MAX_SUMMARY = 500
END_REASONS = ("concluida", "sem_interesse", "numero_errado", "retornar_depois", "outro")
MAX_FAREWELL = 200
# Tempo máximo para a despedida tocar antes de desligar de qualquer jeito.
FAREWELL_TIMEOUT_SECONDS = 15.0

END_TOOL_SCHEMA: dict[str, Any] = {
    "name": END_TOOL,
    "description": ("Encerra a ligação: fala a despedida (sem poder ser interrompida) e desliga."),
    "parameters": {
        "type": "object",
        "properties": {
            "motivo": {"type": "string", "enum": list(END_REASONS)},
            "despedida": {
                "type": "string",
                "maxLength": MAX_FAREWELL,
                "description": "Uma frase curta de despedida, em português, a ser falada.",
            },
        },
        "required": ["motivo", "despedida"],
        "additionalProperties": False,
    },
}

OPT_OUT_TOOL_SCHEMA: dict[str, Any] = {
    "name": OPT_OUT_TOOL,
    "description": (
        "A pessoa pediu para não receber mais ligações. Registra o pedido, confirma "
        "com uma frase fixa e encerra a ligação."
    ),
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}


TRANSFER_TOOL_SCHEMA: dict[str, Any] = {
    "name": TRANSFER_TOOL,
    "description": (
        "Transfere a ligação para uma pessoa da equipe. A ferramenta avisa o lead; não "
        "escreva o aviso."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "motivo": {"type": "string", "enum": list(TRANSFER_REASONS)},
            "resumo": {
                "type": "string",
                "maxLength": MAX_SUMMARY,
                "description": "O que a pessoa da equipe precisa saber do lead, em 1 a 3 frases.",
            },
        },
        "required": ["motivo", "resumo"],
        "additionalProperties": False,
    },
}


@dataclass(frozen=True)
class TransferResult:
    ok: bool
    detail: str = ""


class CallIO(Protocol):
    """O que o controle precisa da sessão de voz (o worker implementa com o LiveKit)."""

    def say(self, text: str) -> Awaitable[None]:
        """Fala o texto sem permitir interrupção e espera terminar de tocar."""
        ...

    def interrupt(self) -> None:
        """Interrompe o que o agente estiver falando."""
        ...

    def hang_up(self) -> Awaitable[None]:
        """Desliga a ligação."""
        ...

    def transfer(self, target_e164: str) -> Awaitable[TransferResult]:
        """Transfere a ligação (SIP REFER) e diz se deu certo."""
        ...


# --- detector de opt-out -------------------------------------------------------------

_NOT_LATER = r"(?! (tarde|depois|cedo|pra frente|para frente|perto|rapido))"
_NOT_NOW = r"(?! (agora|hoje|nesse momento|neste momento|nessa hora|por enquanto))"
_OPT_OUT_PATTERNS = [
    rf"\bnao (me )?(ligue|ligues|liguem|liga|ligar|telefone|telefonem|telefona) "
    rf"(mais|nunca mais|de novo|novamente){_NOT_LATER}\b",
    r"\b(para|pare|parem|parar) de (me )?(ligar|telefonar)\b",
    rf"\bnao quero (mais )?(receber )?(ligacao|ligacoes|telefonema|telefonemas|"
    rf"contato|que (voces )?(me )?liguem)( de voces)?( mais)?{_NOT_NOW}\b",
    r"\b(tira|tire|tirem|tirar|remove|remova|removam|retira|retire|apaga|apague|"
    r"exclui|exclua|excluam) (o |esse |este )?(meu )?(numero|telefone|contato|cadastro)"
    r"( da (lista|base))?\b",
    r"\bme (tira|tire|tirem|remove|remova|exclui|exclua|retira|retire) "
    r"(da|dessa|desta|de) (lista|base|cadastro)",
    r"\bdescadastr",
]
_OPT_OUT_RE = re.compile("|".join(f"(?:{p})" for p in _OPT_OUT_PATTERNS))


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    letters = re.sub(r"[^a-z0-9 ]+", " ", no_accents)
    return " ".join(letters.split())


def detect_opt_out(text: str) -> bool:
    """Pedido explícito para não receber mais ligações (frases comuns em PT-BR).

    É uma rede de segurança para o caso de o LLM não chamar a ferramenta; por isso só
    reconhece pedidos inequívocos. "Não tenho interesse" ou "me liga mais tarde" não são
    opt-out.
    """
    return bool(_OPT_OUT_RE.search(_normalize(text)))


# --- caixa postal --------------------------------------------------------------------

_VOICEMAIL_PATTERNS = [
    r"\bcaixa (postal|de mensagens?)\b",
    r"\bdeixe (a |o )?(sua |seu )?(mensagem|recado)\b",
    r"\b(grave|gravar|deixar) (a |o )?(sua |seu )?(mensagem|recado)\b",
    r"\b(apos o|apos|depois do) (sinal|bip|beep)\b",
    r"\b(esta|estar) (fora da area|desligado|indisponivel)\b",
    r"\bfora da area de (servico|cobertura)\b",
    r"\bnao (pode|podemos|consegue) atender (no momento|agora)\b",
    r"\bnumero (chamado |discado )?(nao existe|esta incorreto|inexistente)\b",
    r"\bmensagem para o numero\b",
]
_VOICEMAIL_RE = re.compile("|".join(f"(?:{p})" for p in _VOICEMAIL_PATTERNS))


def detect_voicemail(text: str) -> bool:
    """Frases típicas de caixa postal e de mensagens de operadora no Brasil."""
    return bool(_VOICEMAIL_RE.search(_normalize(text)))


# AMD do LiveKit: categoria → (encerrar?, motivo)
_AMD_HANG_UP = {
    "machine-vm": "caixa_postal",
    "machine-unavailable": "indisponivel",
    "machine-ivr": "atendimento_automatico",
    "machine-screening": "triagem_automatica",
}


def amd_outcome(category: str) -> str | None:
    """Motivo para encerrar conforme a categoria do AMD; None = é gente (ou incerto)."""
    return _AMD_HANG_UP.get(category)


# --- silêncio ------------------------------------------------------------------------

SilenceAction = Literal["prompt", "hang_up"]


class SilenceMonitor:
    """Decide o que fazer quando o LiveKit marca o lead como ausente ("away")."""

    def __init__(self, max_prompts: int) -> None:
        self.max_prompts = max_prompts
        self.prompts = 0

    def on_user_state(self, state: str) -> SilenceAction | None:
        if state == "speaking":
            self.prompts = 0
            return None
        if state != "away":
            return None
        if self.prompts < self.max_prompts:
            self.prompts += 1
            return "prompt"
        return "hang_up"


# --- controle ------------------------------------------------------------------------


class CallControl:
    """Encerramento único da ligação, venha de onde vier (LLM, detector, silêncio)."""

    def __init__(self, io: CallIO, *, call_ref: str, transfer_target: str | None = None) -> None:
        self._io = io
        self.call_ref = call_ref
        self.transfer_target = transfer_target
        self.ended = False
        self.end_reason: str | None = None
        self.opt_out_source: str | None = None
        # Triagem aberta: ainda pode ser caixa postal (fecha quando o AMD vê uma pessoa).
        self.screening = True
        self.transferring = False
        self.transfer_failed = False
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def busy(self) -> bool:
        """Encerrada ou em transferência: avisos de silêncio não se aplicam."""
        return self.ended or self.transferring

    async def end(self, reason: str, farewell: str | None, *, interrupt: bool = False) -> bool:
        """Fala a despedida (se houver) e desliga. Só a primeira chamada tem efeito."""
        if self.ended:
            return False
        self.ended = True
        self.end_reason = reason
        logger.info("encerrando ligação", extra={"call_ref": self.call_ref, "reason": reason})
        try:
            if interrupt:
                self._io.interrupt()
            if farewell:
                await asyncio.wait_for(self._io.say(farewell), FAREWELL_TIMEOUT_SECONDS)
        except Exception:
            # A despedida falhou (TTS, timeout): desliga mesmo assim.
            logger.exception("despedida não tocou", extra={"call_ref": self.call_ref})
        finally:
            await self._io.hang_up()
        return True

    async def opt_out(self, source: Literal["llm", "detector"]) -> bool:
        if self.opt_out_source is not None:
            return False
        self.opt_out_source = source
        # Evento para a lista de bloqueio (gravada no banco a partir da Fase 3).
        logger.warning("opt-out", extra={"call_ref": self.call_ref, "source": source})
        # Se já estava encerrando por outro motivo, o pedido fica registrado assim mesmo.
        await self.end("opt_out", OPT_OUT_CONFIRMATION, interrupt=source == "detector")
        return True

    async def on_silence(self) -> None:
        await self.end("silencio", SILENCE_GOODBYE)

    async def machine_detected(self, reason: str) -> None:
        """Caixa postal ou atendimento automático: desliga sem deixar recado."""
        await self.end(reason, None, interrupt=True)

    def close_screening(self) -> None:
        self.screening = False

    def _claim_transfer(self) -> bool:
        if self.transfer_target is None or self.busy or self.transfer_failed:
            return False
        # Marca já, antes de qualquer espera: silêncio e outra chamada não entram.
        self.transferring = True
        return True

    async def transfer(self, reason: str, summary: str) -> bool:
        """Avisa o lead e transfere. Em falha, avisa e a conversa continua."""
        if not self._claim_transfer():
            return False
        return await self._run_transfer(reason, summary)

    async def _run_transfer(self, reason: str, summary: str) -> bool:
        assert self.transfer_target is not None
        # O resumo é para quem recebe (na Fase 3 vai para sdr.handoffs).
        logger.info(
            "transferindo",
            extra={"call_ref": self.call_ref, "reason": reason, "summary": summary},
        )
        try:
            await asyncio.wait_for(self._io.say(TRANSFER_ANNOUNCEMENT), FAREWELL_TIMEOUT_SECONDS)
            result = await self._io.transfer(self.transfer_target)
        except Exception as exc:
            logger.exception("erro na transferência", extra={"call_ref": self.call_ref})
            result = TransferResult(ok=False, detail=type(exc).__name__)
        if result.ok:
            # O lead saiu da sala: a ligação agora é entre ele e a equipe.
            self.ended = True
            self.end_reason = "transferida"
            self.transferring = False
            logger.info("transferida", extra={"call_ref": self.call_ref})
            return True
        self.transferring = False
        self.transfer_failed = True
        logger.warning(
            "transferência falhou",
            extra={"call_ref": self.call_ref, "detail": result.detail},
        )
        try:
            await asyncio.wait_for(self._io.say(TRANSFER_FAILED), FAREWELL_TIMEOUT_SECONDS)
        except Exception:
            logger.exception("aviso de falha não tocou", extra={"call_ref": self.call_ref})
        return False

    def spawn(self, coro: Awaitable[Any]) -> None:
        """Roda em segundo plano (de dentro de uma ferramenta, esperar a fala trava)."""
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def on_user_transcript(self, text: str, *, is_final: bool) -> None:
        if not is_final or self.ended:
            return
        if detect_opt_out(text):
            self.spawn(self.opt_out("detector"))
        elif self.screening and detect_voicemail(text):
            self.spawn(self.machine_detected("caixa_postal"))

    def tools(self) -> list[Tool]:
        @function_tool(raw_schema=END_TOOL_SCHEMA)
        async def encerrar_ligacao(raw_arguments: dict[str, Any]) -> ToolResult:
            reason = raw_arguments.get("motivo")
            reason = reason if reason in END_REASONS else "outro"
            farewell = " ".join(str(raw_arguments.get("despedida") or "").split())
            self.spawn(self.end(reason, farewell[:MAX_FAREWELL] or GOODBYE))
            return ToolResult("Encerrando a ligação.", reply_required=False)

        @function_tool(raw_schema=OPT_OUT_TOOL_SCHEMA)
        async def registrar_opt_out(raw_arguments: dict[str, Any]) -> ToolResult:
            self.spawn(self.opt_out("llm"))
            return ToolResult("Opt-out registrado; encerrando.", reply_required=False)

        tools: list[Tool] = [encerrar_ligacao, registrar_opt_out]
        if self.transfer_target is None:
            return tools

        @function_tool(raw_schema=TRANSFER_TOOL_SCHEMA)
        async def transferir_para_humano(raw_arguments: dict[str, Any]) -> ToolResult:
            if self.transfer_failed:
                return ToolResult(
                    "A transferência já falhou nesta ligação. Diga que a equipe vai ligar "
                    "de volta e siga a conversa."
                )
            reason = raw_arguments.get("motivo")
            reason = reason if reason in TRANSFER_REASONS else "outro"
            summary = " ".join(str(raw_arguments.get("resumo") or "").split())[:MAX_SUMMARY]
            if not self._claim_transfer():
                return ToolResult("Não é possível transferir agora.", reply_required=False)
            self.spawn(self._run_transfer(reason, summary))
            return ToolResult("Transferindo.", reply_required=False)

        tools.append(transferir_para_humano)
        return tools


class CallAgent(Agent):
    """Agente de ligação: instruções + regras de controle + ferramentas de encerramento."""

    def __init__(
        self, *, instructions: str, control: CallControl, extra_tools: list[Tool] | None = None
    ) -> None:
        self.control = control
        transfer_rule = TRANSFER_RULE if control.transfer_target else NO_TRANSFER_RULE
        super().__init__(
            instructions=f"{instructions.rstrip()}\n\n{CALL_RULES}{transfer_rule}",
            tools=[*(extra_tools or []), *control.tools()],
        )


def silence_handler(
    monitor: SilenceMonitor, control: CallControl, prompt: Callable[[], None]
) -> Callable[[str], None]:
    """Liga o SilenceMonitor ao controle: avisa ou encerra conforme o estado do lead."""

    def handle(state: str) -> None:
        if control.busy:
            return
        action = monitor.on_user_state(state)
        if action == "prompt":
            prompt()
        elif action == "hang_up":
            control.spawn(control.on_silence())

    return handle
