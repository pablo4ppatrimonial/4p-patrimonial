import json
from pathlib import Path

import pytest
from livekit.agents.llm import ToolError

from sdr_core.spin import SpinScript, SpinTracker, example_script_dict
from sdr_voice.call_flow import CallControl
from sdr_voice.config import MissingSettingsError, VoiceSettings
from sdr_voice.spin_agent import (
    TOOL_NAME,
    TOOL_SCHEMA,
    ScriptFileError,
    SpinAgent,
    handle_tool_call,
    load_script,
    opening,
)


class FakeIO:
    async def say(self, text: str) -> None: ...

    def interrupt(self) -> None: ...

    async def hang_up(self) -> None: ...


def _script_dict() -> dict:
    data = example_script_dict()
    data["name"] = "Prospecção"
    data["company_context"] = "Consultoria para pequenas empresas."
    return data


def _write(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "roteiro.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_carrega_o_json_exportado_da_api(tmp_path: Path) -> None:
    exported = {
        **_script_dict(),
        "id": "e5f1",
        "version": 3,
        "is_published": True,
        "versions": [],
    }
    script = load_script(_write(tmp_path, exported))
    assert script.name == "Prospecção"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{nao é json", "não foi possível ler"),
        ("[]", "objeto JSON"),
    ],
)
def test_arquivo_ilegivel_explica_o_erro(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "roteiro.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ScriptFileError, match=message):
        load_script(path)


def test_arquivo_inexistente_e_rascunho_sao_recusados(tmp_path: Path) -> None:
    with pytest.raises(ScriptFileError, match="não foi possível ler"):
        load_script(tmp_path / "nao-existe.json")
    with pytest.raises(ScriptFileError, match="rascunho"):
        load_script(_write(tmp_path, {**_script_dict(), "is_published": False}))
    with pytest.raises(ScriptFileError, match="contexto da empresa"):
        load_script(_write(tmp_path, {**_script_dict(), "company_context": ""}))


def test_ferramenta_registra_e_devolve_o_proximo_foco() -> None:
    tracker = SpinTracker(SpinScript.from_dict(_script_dict()))
    reply = handle_tool_call(
        tracker, {"etapa": "situation", "objetivo": 1, "resumo": "Usa planilhas hoje."}
    )
    assert reply.startswith("Registrado. Próximo foco sugerido: Problema")
    summary = tracker.summary()
    assert summary["stages"]["situation"]["notes"] == ["Usa planilhas hoje."]
    assert summary["order"] == ["situation"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"etapa": "fechamento", "objetivo": 1, "resumo": "x"},
        {"etapa": "problem", "objetivo": 9, "resumo": "x"},
        {"etapa": "problem", "objetivo": "1", "resumo": "x"},
        {"etapa": "problem", "objetivo": True, "resumo": "x"},
    ],
)
def test_argumento_invalido_vira_erro_para_o_llm(arguments: dict) -> None:
    tracker = SpinTracker(SpinScript.from_dict(_script_dict()))
    with pytest.raises(ToolError):
        handle_tool_call(tracker, arguments)
    assert tracker.summary()["order"] == []


def test_esquema_da_ferramenta_lista_as_quatro_etapas() -> None:
    params = TOOL_SCHEMA["parameters"]
    assert TOOL_SCHEMA["name"] == TOOL_NAME
    assert params["properties"]["etapa"]["enum"] == [
        "situation",
        "problem",
        "implication",
        "need_payoff",
    ]
    assert set(params["required"]) == {"etapa", "objetivo", "resumo"}


def test_agente_usa_o_roteiro_e_expoe_a_ferramenta() -> None:
    agent = SpinAgent(
        SpinScript.from_dict(_script_dict()),
        agent_name="Lia",
        company_name="Acme",
        control=CallControl(FakeIO(), call_ref="abc123"),
    )
    assert "Consultoria para pequenas empresas." in agent.instructions
    assert "inteligência artificial" in agent.instructions
    assert TOOL_NAME in agent.instructions
    assert [tool.info.name for tool in agent.tools] == [
        TOOL_NAME,
        "encerrar_ligacao",
        "registrar_opt_out",
    ]
    assert "registrar_opt_out" in agent.instructions


def test_abertura_identifica_ia_e_empresa() -> None:
    text = opening("Lia", "Acme")
    assert "inteligência artificial" in text and "Acme" in text and "Lia" in text
    assert "transcrita" in text


def test_roteiro_exige_nome_da_empresa(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "LIVEKIT_SIP_OUTBOUND_TRUNK_ID",
        "DEEPGRAM_API_KEY",
        "ANTHROPIC_API_KEY",
        "CARTESIA_API_KEY",
        "CARTESIA_VOICE_ID",
    ):
        monkeypatch.setenv(name, "valor-de-teste")
    monkeypatch.setenv("VOICE_SPIN_SCRIPT_FILE", "roteiro.json")
    monkeypatch.delenv("VOICE_COMPANY_NAME", raising=False)
    settings = VoiceSettings(_env_file=None)
    with pytest.raises(MissingSettingsError) as exc:
        settings.require_worker()
    assert exc.value.names == ["VOICE_COMPANY_NAME"]


def test_ferramenta_chega_ao_claude_no_formato_da_api() -> None:
    from livekit.agents import llm

    agent = SpinAgent(
        SpinScript.from_dict(_script_dict()),
        agent_name="Lia",
        company_name="Acme",
        control=CallControl(FakeIO(), call_ref="abc123"),
    )
    payload, *_ = llm.ToolContext(agent.tools).parse_function_tools("anthropic", strict=True)
    assert payload["name"] == TOOL_NAME
    assert payload["input_schema"] == TOOL_SCHEMA["parameters"]
    # Ferramenta "raw" não vai em modo strict: mínimo e tamanho máximo valem como dica.
    assert "strict" not in payload


def test_check_recusa_roteiro_invalido_antes_de_subir_o_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from sdr_voice import check

    monkeypatch.chdir(tmp_path)  # sem .env do projeto
    for name in (
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "LIVEKIT_SIP_OUTBOUND_TRUNK_ID",
        "DEEPGRAM_API_KEY",
        "ANTHROPIC_API_KEY",
        "CARTESIA_API_KEY",
        "CARTESIA_VOICE_ID",
    ):
        monkeypatch.setenv(name, "valor-de-teste")
    monkeypatch.setenv("VOICE_COMPANY_NAME", "Acme")
    monkeypatch.setenv(
        "VOICE_SPIN_SCRIPT_FILE", str(_write(tmp_path, {**_script_dict(), "is_published": False}))
    )
    assert check.main() == 2
    assert "rascunho" in capsys.readouterr().err

    monkeypatch.setenv("VOICE_SPIN_SCRIPT_FILE", str(_write(tmp_path, _script_dict())))
    assert check.main() == 0
    assert "roteiro SPIN='Prospecção'" in capsys.readouterr().out
