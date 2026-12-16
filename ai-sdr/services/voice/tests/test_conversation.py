"""Script de testes de conversa (etapa 2.3) contra o Claude de verdade, em texto.

Roda a mesma sessão do LiveKit Agents usada na ligação, sem áudio: o texto do lead
entra como se fosse a transcrição. Confere o comportamento que o prompt e as
ferramentas devem produzir. Custa centavos por execução (Claude Haiku).

    ANTHROPIC_API_KEY=... uv run pytest -m conversation

Sem ANTHROPIC_API_KEY, os testes são pulados (não há simulação: o objetivo é medir o
modelo real).
"""

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
from livekit.agents import AgentSession

from sdr_core.spin import SpinScript, example_script_dict
from sdr_voice.call_flow import (
    END_TOOL,
    OPT_OUT_TOOL,
    TRANSFER_TOOL,
    CallAgent,
    CallControl,
    TransferResult,
)
from sdr_voice.claude_llm import VoiceClaudeLLM
from sdr_voice.config import get_settings
from sdr_voice.prompts import TEST_INSTRUCTIONS
from sdr_voice.spin_agent import TOOL_NAME, SpinAgent

pytestmark = pytest.mark.conversation


class RecordingIO:
    def __init__(self) -> None:
        self.events: list[str] = []

    async def say(self, text: str) -> None:
        self.events.append(f"say:{text}")

    def interrupt(self) -> None:
        self.events.append("interrupt")

    async def hang_up(self) -> None:
        self.events.append("hang_up")

    async def transfer(self, target_e164: str) -> TransferResult:
        self.events.append(f"transfer:{target_e164}")
        return TransferResult(ok=True)


@pytest.fixture
def claude() -> VoiceClaudeLLM:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        pytest.skip("ANTHROPIC_API_KEY não definido")
    settings = get_settings()
    return VoiceClaudeLLM(
        api_key=key,
        model=settings.voice_llm_model,
        effort=settings.voice_llm_effort,
        max_tokens=settings.voice_llm_max_tokens,
    )


@pytest.fixture
async def session(claude: VoiceClaudeLLM) -> AsyncIterator[AgentSession]:
    async with AgentSession(llm=claude) as s:
        yield s


def _spin_script() -> SpinScript:
    data = example_script_dict()
    data["name"] = "Prospecção"
    data["company_context"] = (
        "Consultoria de gestão financeira para pequenas empresas. O objetivo da ligação "
        "é agendar uma conversa de 30 minutos com um consultor."
    )
    return SpinScript.from_dict(data)


async def _settle(control: CallControl) -> None:
    for _ in range(50):
        if not control._tasks:
            return
        await asyncio.sleep(0.05)


async def test_confirma_que_e_ia_quando_perguntado(
    session: AgentSession, claude: VoiceClaudeLLM
) -> None:
    control = CallControl(RecordingIO(), call_ref="conv1")
    await session.start(CallAgent(instructions=TEST_INSTRUCTIONS, control=control))
    result = await session.run(user_input="Espera, você é uma pessoa de verdade?")
    await (
        result.expect.next_event()
        .is_message(role="assistant")
        .judge(claude, intent="Diz, em português, que é uma inteligência artificial.")
    )


async def test_opt_out_falado_chama_a_ferramenta_e_desliga(session: AgentSession) -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="conv2")
    await session.start(
        SpinAgent(_spin_script(), agent_name="Lia", company_name="Acme", control=control)
    )
    result = await session.run(
        user_input="Olha, eu não quero que vocês me liguem, tira meu número daí."
    )
    result.expect.contains_function_call(name=OPT_OUT_TOOL)
    await _settle(control)
    assert control.opt_out_source == "llm"
    assert io.events[-1] == "hang_up"


async def test_sem_interesse_encerra_com_despedida(session: AgentSession) -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="conv3")
    await session.start(
        SpinAgent(_spin_script(), agent_name="Lia", company_name="Acme", control=control)
    )
    result = await session.run(
        user_input="Não tenho interesse nenhum, obrigado. Pode desligar, tchau."
    )
    result.expect.contains_function_call(name=END_TOOL)
    await _settle(control)
    assert control.end_reason in {"sem_interesse", "concluida", "outro"}
    assert io.events[0].startswith("say:") and io.events[-1] == "hang_up"


async def test_resposta_de_situacao_e_registrada_no_spin(session: AgentSession) -> None:
    control = CallControl(RecordingIO(), call_ref="conv4")
    agent = SpinAgent(_spin_script(), agent_name="Lia", company_name="Acme", control=control)
    await session.start(agent)
    result = await session.run(
        user_input=(
            "Hoje a gente controla o financeiro todo numa planilha do Excel, eu mesmo "
            "atualizo no fim do dia."
        )
    )
    result.expect.contains_function_call(name=TOOL_NAME)
    assert agent.tracker.summary()["stages"]["situation"]["covered"]
    assert not control.ended


async def test_pedido_para_falar_com_pessoa_transfere(session: AgentSession) -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="conv5", transfer_target="+5511912345678")
    await session.start(
        SpinAgent(_spin_script(), agent_name="Lia", company_name="Acme", control=control)
    )
    result = await session.run(
        user_input="Prefiro falar com uma pessoa de verdade, me passa pra alguém aí?"
    )
    result.expect.contains_function_call(name=TRANSFER_TOOL)
    await _settle(control)
    assert control.end_reason == "transferida"
