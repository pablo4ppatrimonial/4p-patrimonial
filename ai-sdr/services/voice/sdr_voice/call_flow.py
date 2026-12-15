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
"""

import asyncio
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Protocol

from livekit.agents import Agent
from livekit.agents.llm import Tool, ToolResult, function_tool

from sdr_voice.prompts import CALL_RULES, GOODBYE, OPT_OUT_CONFIRMATION, SILENCE_GOODBYE

logger = logging.getLogger("sdr_voice")

END_TOOL = "encerrar_ligacao"
OPT_OUT_TOOL = "registrar_opt_out"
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

    def __init__(self, io: CallIO, *, call_ref: str) -> None:
        self._io = io
        self.call_ref = call_ref
        self.ended = False
        self.end_reason: str | None = None
        self.opt_out_source: str | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def end(self, reason: str, farewell: str, *, interrupt: bool = False) -> bool:
        """Fala a despedida e desliga. Só a primeira chamada tem efeito."""
        if self.ended:
            return False
        self.ended = True
        self.end_reason = reason
        logger.info("encerrando ligação", extra={"call_ref": self.call_ref, "reason": reason})
        try:
            if interrupt:
                self._io.interrupt()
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

    def spawn(self, coro: Awaitable[Any]) -> None:
        """Roda em segundo plano (de dentro de uma ferramenta, esperar a fala trava)."""
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def on_user_transcript(self, text: str, *, is_final: bool) -> None:
        if is_final and not self.ended and detect_opt_out(text):
            self.spawn(self.opt_out("detector"))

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

        return [encerrar_ligacao, registrar_opt_out]


class CallAgent(Agent):
    """Agente de ligação: instruções + regras de controle + ferramentas de encerramento."""

    def __init__(
        self, *, instructions: str, control: CallControl, extra_tools: list[Tool] | None = None
    ) -> None:
        self.control = control
        super().__init__(
            instructions=f"{instructions.rstrip()}\n\n{CALL_RULES}",
            tools=[*(extra_tools or []), *control.tools()],
        )


def silence_handler(
    monitor: SilenceMonitor, control: CallControl, prompt: Callable[[], None]
) -> Callable[[str], None]:
    """Liga o SilenceMonitor ao controle: avisa ou encerra conforme o estado do lead."""

    def handle(state: str) -> None:
        if control.ended:
            return
        action = monitor.on_user_state(state)
        if action == "prompt":
            prompt()
        elif action == "hang_up":
            control.spawn(control.on_silence())

    return handle
