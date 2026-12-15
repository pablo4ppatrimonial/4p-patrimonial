import asyncio

import pytest
from livekit.agents import llm

from sdr_voice.call_flow import (
    END_TOOL,
    OPT_OUT_TOOL,
    CallAgent,
    CallControl,
    SilenceMonitor,
    detect_opt_out,
    silence_handler,
)
from sdr_voice.prompts import GOODBYE, OPT_OUT_CONFIRMATION, SILENCE_GOODBYE


class RecordingIO:
    def __init__(self, *, fail_say: bool = False) -> None:
        self.events: list[str] = []
        self.fail_say = fail_say

    async def say(self, text: str) -> None:
        self.events.append(f"say:{text}")
        if self.fail_say:
            raise RuntimeError("tts caiu")

    def interrupt(self) -> None:
        self.events.append("interrupt")

    async def hang_up(self) -> None:
        self.events.append("hang_up")


@pytest.mark.parametrize(
    "text",
    [
        "Não me liga mais, por favor.",
        "nao me liguem mais",
        "Por favor, para de me ligar!",
        "Parem de ligar pra cá",
        "Não quero mais receber ligação de vocês",
        "Não quero receber ligações",
        "Tira meu número da lista",
        "Remove o meu telefone, por favor",
        "Me tira dessa lista",
        "Quero me descadastrar",
        "NÃO ME LIGUEM NUNCA MAIS",
        "não me ligue de novo",
    ],
)
def test_detecta_pedidos_claros_de_opt_out(text: str) -> None:
    assert detect_opt_out(text)


@pytest.mark.parametrize(
    "text",
    [
        "Não tenho interesse, obrigado.",
        "Me liga mais tarde, estou dirigindo.",
        "Não me liga mais tarde não, liga amanhã cedo.",
        "Agora não posso falar.",
        "Não quero receber ligação agora, estou numa reunião.",
        "Pode me ligar mais vezes se precisar.",
        "Meu número mudou, anota o novo.",
        "Não, tudo bem, pode continuar.",
        "",
    ],
)
def test_nao_confunde_outras_frases_com_opt_out(text: str) -> None:
    assert not detect_opt_out(text)


async def test_encerrar_fala_a_despedida_e_desliga_uma_vez() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    assert await control.end("concluida", "Até amanhã!")
    assert not await control.end("outro", "de novo")
    assert io.events == ["say:Até amanhã!", "hang_up"]
    assert control.end_reason == "concluida"


async def test_desliga_mesmo_se_a_despedida_falhar() -> None:
    io = RecordingIO(fail_say=True)
    control = CallControl(io, call_ref="abc")
    await control.end("concluida", "Tchau")
    assert io.events[-1] == "hang_up"


async def test_opt_out_pelo_detector_interrompe_confirma_e_desliga() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    control.on_user_transcript("não me liguem mais", is_final=False)
    await asyncio.sleep(0)
    assert io.events == []  # só fala final conta
    control.on_user_transcript("não me liguem mais", is_final=True)
    await asyncio.sleep(0.01)
    assert io.events == ["interrupt", f"say:{OPT_OUT_CONFIRMATION}", "hang_up"]
    assert control.opt_out_source == "detector"
    assert control.end_reason == "opt_out"


async def test_opt_out_duplo_llm_e_detector_tem_um_efeito_so() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    await asyncio.gather(control.opt_out("llm"), control.opt_out("detector"))
    assert io.events == [f"say:{OPT_OUT_CONFIRMATION}", "hang_up"]
    assert control.opt_out_source == "llm"


async def test_opt_out_durante_outro_encerramento_fica_registrado() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    await control.end("sem_interesse", "Tchau")
    await control.opt_out("llm")
    assert control.opt_out_source == "llm"
    assert io.events == ["say:Tchau", "hang_up"]


def _tool(control: CallControl, name: str):
    return next(t for t in control.tools() if t.info.name == name)


async def test_ferramentas_encerram_sem_pedir_nova_resposta_ao_llm() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    result = await _tool(control, END_TOOL)(
        raw_arguments={"motivo": "inventado", "despedida": "  Valeu,   até logo! "}
    )
    assert result.reply_required is False
    await asyncio.sleep(0.01)
    assert io.events == ["say:Valeu, até logo!", "hang_up"]
    assert control.end_reason == "outro"  # motivo fora da lista


async def test_despedida_vazia_usa_a_padrao() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    await _tool(control, END_TOOL)(raw_arguments={"motivo": "concluida", "despedida": ""})
    await asyncio.sleep(0.01)
    assert io.events[0] == f"say:{GOODBYE}"


async def test_ferramenta_de_opt_out() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    result = await _tool(control, OPT_OUT_TOOL)(raw_arguments={})
    assert result.reply_required is False
    await asyncio.sleep(0.01)
    assert control.opt_out_source == "llm"
    assert io.events == [f"say:{OPT_OUT_CONFIRMATION}", "hang_up"]


def test_silencio_avisa_e_depois_encerra() -> None:
    monitor = SilenceMonitor(max_prompts=1)
    assert monitor.on_user_state("away") == "prompt"
    assert monitor.on_user_state("listening") is None
    assert monitor.on_user_state("away") == "hang_up"


def test_fala_do_lead_zera_os_avisos_de_silencio() -> None:
    monitor = SilenceMonitor(max_prompts=1)
    assert monitor.on_user_state("away") == "prompt"
    monitor.on_user_state("speaking")
    assert monitor.on_user_state("away") == "prompt"


def test_sem_avisos_desliga_no_primeiro_silencio() -> None:
    assert SilenceMonitor(max_prompts=0).on_user_state("away") == "hang_up"


async def test_handler_de_silencio_liga_monitor_e_controle() -> None:
    io = RecordingIO()
    control = CallControl(io, call_ref="abc")
    prompts: list[int] = []
    handle = silence_handler(SilenceMonitor(1), control, lambda: prompts.append(1))
    handle("away")
    assert prompts == [1]
    handle("away")
    await asyncio.sleep(0.01)
    assert io.events == [f"say:{SILENCE_GOODBYE}", "hang_up"]
    handle("away")  # depois de encerrar, nada mais acontece
    assert prompts == [1]


def test_agente_de_ligacao_tem_regras_e_ferramentas() -> None:
    agent = CallAgent(instructions="Base.", control=CallControl(RecordingIO(), call_ref="x"))
    assert agent.instructions.startswith("Base.")
    assert OPT_OUT_TOOL in agent.instructions and END_TOOL in agent.instructions
    payloads = llm.ToolContext(agent.tools).parse_function_tools("anthropic")
    assert [p["name"] for p in payloads] == [END_TOOL, OPT_OUT_TOOL]
    assert payloads[0]["input_schema"]["properties"]["motivo"]["enum"][0] == "concluida"
