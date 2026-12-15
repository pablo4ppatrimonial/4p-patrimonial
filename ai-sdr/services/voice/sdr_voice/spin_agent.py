"""Agente com roteiro SPIN (etapa 2.4).

O roteiro vem de um arquivo JSON exportado da API (`GET /orgs/{org}/spin-scripts/{id}`),
indicado em VOICE_SPIN_SCRIPT_FILE. As instruções do agente são montadas a partir dele
(fixas durante a ligação, então o prompt fica em cache). Durante a conversa, o LLM chama
a ferramenta `registrar_spin` quando o lead responde algo que cumpre um objetivo; o
`SpinTracker` guarda a cobertura e devolve o próximo foco. No fim, o resumo da cobertura
vai para o log (e, na Fase 3, para sdr.call_analyses.spin).
"""

import json
from pathlib import Path
from typing import Any

from livekit.agents.llm import ToolError, function_tool

from sdr_core.spin import (
    MAX_NOTE,
    STAGE_ORDER,
    ScriptError,
    SpinScript,
    SpinTracker,
    build_instructions,
)
from sdr_voice.call_flow import CallAgent, CallControl
from sdr_voice.prompts import TRANSCRIPTION_NOTICE

TOOL_NAME = "registrar_spin"

TOOL_SCHEMA: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": (
        "Registra que o lead deu uma resposta que cumpre um objetivo do roteiro SPIN. "
        "Devolve o próximo foco sugerido. Não é falado ao lead."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "etapa": {
                "type": "string",
                "enum": [stage.value for stage in STAGE_ORDER],
                "description": "Etapa SPIN do objetivo cumprido.",
            },
            "objetivo": {
                "type": "integer",
                "minimum": 1,
                "description": "Número do objetivo na etapa, como nas instruções.",
            },
            "resumo": {
                "type": "string",
                "maxLength": MAX_NOTE,
                "description": "Resumo curto, em terceira pessoa, do que o lead disse.",
            },
        },
        "required": ["etapa", "objetivo", "resumo"],
        "additionalProperties": False,
    },
}


class ScriptFileError(RuntimeError):
    """O arquivo do roteiro não pôde ser lido ou é inválido."""


def load_script(path: str | Path) -> SpinScript:
    """Lê e valida o roteiro. Campos extras da API (id, versão...) são ignorados."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ScriptFileError(f"não foi possível ler o roteiro em {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ScriptFileError(f"o roteiro em {path} deve ser um objeto JSON")
    if data.get("is_published") is False:
        raise ScriptFileError(
            f"o roteiro em {path} é um rascunho; publique-o e exporte a versão publicada"
        )
    try:
        return SpinScript.from_dict(data)
    except ScriptError as exc:
        raise ScriptFileError(f"roteiro inválido em {path}: {exc}") from exc


def handle_tool_call(tracker: SpinTracker, arguments: dict[str, Any]) -> str:
    """Executa `registrar_spin`. Argumento inválido vira ToolError (o LLM vê e corrige)."""
    objective = arguments.get("objetivo")
    if isinstance(objective, bool) or not isinstance(objective, int):
        raise ToolError("objetivo deve ser um número inteiro")
    note = arguments.get("resumo")
    try:
        return tracker.record(
            str(arguments.get("etapa")), objective, note if isinstance(note, str) else ""
        )
    except ScriptError as exc:
        raise ToolError(str(exc)) from exc


def opening(agent_name: str, company_name: str) -> str:
    """Abertura fixa (não passa pelo LLM): identifica a IA, a empresa e a transcrição.

    Enquanto só números do time recebem ligação, a abertura avisa que é um teste.
    """
    return (
        f"Olá! Aqui é {agent_name}, da {company_name}. Eu sou uma inteligência artificial, "
        f"esta é uma ligação de teste do time e {TRANSCRIPTION_NOTICE}. "
        "Você tem um minutinho?"
    )


class SpinAgent(CallAgent):
    def __init__(
        self,
        script: SpinScript,
        *,
        agent_name: str,
        company_name: str,
        control: CallControl,
    ) -> None:
        self.tracker = SpinTracker(script)

        @function_tool(raw_schema=TOOL_SCHEMA)
        async def registrar_spin(raw_arguments: dict[str, Any]) -> str:
            return handle_tool_call(self.tracker, raw_arguments)

        super().__init__(
            instructions=build_instructions(
                script, agent_name=agent_name, company_name=company_name, tool_name=TOOL_NAME
            ),
            control=control,
            extra_tools=[registrar_spin],
        )
