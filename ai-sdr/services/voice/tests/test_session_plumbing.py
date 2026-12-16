"""As ferramentas de controle funcionam dentro de uma AgentSession de verdade.

Usa um LLM roteirizado (devolve chamadas de ferramenta pré-definidas) só para provar a
integração com o LiveKit Agents: a ferramenta roda na sessão, não pede nova resposta ao
LLM e o encerramento acontece. O comportamento do Claude real fica em
test_conversation.py.
"""

import asyncio
import json
from typing import Any

from livekit.agents import AgentSession, llm
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

from sdr_core.spin import SpinScript, example_script_dict
from sdr_voice.call_flow import END_TOOL, OPT_OUT_TOOL, TRANSFER_TOOL, CallControl, TransferResult
from sdr_voice.prompts import OPT_OUT_CONFIRMATION, TRANSFER_ANNOUNCEMENT
from sdr_voice.spin_agent import TOOL_NAME, SpinAgent


class _Stream(llm.LLMStream):
    def __init__(self, owner: "ScriptedLLM", calls: list[tuple[str, dict]], **kw: Any) -> None:
        super().__init__(owner, **kw)
        self._calls = calls

    async def _run(self) -> None:
        for index, (name, args) in enumerate(self._calls):
            self._event_ch.send_nowait(
                llm.ChatChunk(
                    id=f"c{index}",
                    delta=llm.ChoiceDelta(
                        role="assistant",
                        tool_calls=[
                            llm.FunctionToolCall(
                                name=name, arguments=json.dumps(args), call_id=f"call{index}"
                            )
                        ],
                    ),
                )
            )


class ScriptedLLM(llm.LLM):
    """Cada chamada a chat() consome o próximo passo do roteiro."""

    def __init__(self, steps: list[list[tuple[str, dict]]]) -> None:
        super().__init__()
        self.steps = steps
        self.requests = 0

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **_: Any):
        self.requests += 1
        calls = self.steps.pop(0) if self.steps else []
        return _Stream(self, calls, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options)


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


def _agent(control: CallControl) -> SpinAgent:
    data = example_script_dict()
    data.update(name="Prospecção", company_context="Consultoria para pequenas empresas.")
    return SpinAgent(
        SpinScript.from_dict(data), agent_name="Lia", company_name="Acme", control=control
    )


async def _settle(control: CallControl) -> None:
    for _ in range(50):
        if not control._tasks:
            return
        await asyncio.sleep(0.02)


async def test_opt_out_pela_ferramenta_dentro_da_sessao() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="s1")
    model = ScriptedLLM([[(OPT_OUT_TOOL, {})]])
    async with AgentSession(llm=model) as session:
        await session.start(_agent(control))
        result = await session.run(user_input="não me liguem mais")
        result.expect.next_event().is_function_call(name=OPT_OUT_TOOL)
        result.expect.next_event().is_function_call_output()
        result.expect.no_more_events()
        await _settle(control)
    assert model.requests == 1  # reply_required=False: o LLM não foi chamado de novo
    assert io.events == [f"say:{OPT_OUT_CONFIRMATION}", "hang_up"]


async def test_spin_e_encerramento_dentro_da_sessao() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="s2")
    agent = _agent(control)
    model = ScriptedLLM(
        [
            [(TOOL_NAME, {"etapa": "situation", "objetivo": 1, "resumo": "Usa planilha."})],
            [],  # resposta depois da ferramenta do SPIN (sem texto neste roteiro)
            [(END_TOOL, {"motivo": "concluida", "despedida": "Até amanhã!"})],
        ]
    )
    async with AgentSession(llm=model) as session:
        await session.start(agent)
        first = await session.run(user_input="a gente usa planilha")
        first.expect.contains_function_call(name=TOOL_NAME)
        assert agent.tracker.summary()["stages"]["situation"]["notes"] == ["Usa planilha."]
        assert not control.ended
        second = await session.run(user_input="pode marcar amanhã")
        second.expect.contains_function_call(name=END_TOOL)
        await _settle(control)
    assert control.end_reason == "concluida"
    assert io.events == ["say:Até amanhã!", "hang_up"]


async def test_transferencia_dentro_da_sessao() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="s3", transfer_target="+5511912345678")
    model = ScriptedLLM(
        [[(TRANSFER_TOOL, {"motivo": "pediu_humano", "resumo": "Quer falar com vendas."})]]
    )
    async with AgentSession(llm=model) as session:
        await session.start(_agent(control))
        result = await session.run(user_input="quero falar com uma pessoa")
        result.expect.next_event().is_function_call(name=TRANSFER_TOOL)
        result.expect.next_event().is_function_call_output()
        result.expect.no_more_events()
        await _settle(control)
    assert model.requests == 1
    assert io.events == [f"say:{TRANSFER_ANNOUNCEMENT}", "transfer:+5511912345678"]
    assert control.end_reason == "transferida"
