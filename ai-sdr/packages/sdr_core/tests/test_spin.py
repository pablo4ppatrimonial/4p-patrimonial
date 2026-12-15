import copy

import pytest

from sdr_core.spin import (
    MAX_ITEMS_PER_LIST,
    STAGE_ORDER,
    ScriptError,
    SpinScript,
    SpinTracker,
    Stage,
    build_instructions,
    example_script_dict,
)


def script_dict(**overrides):
    data = example_script_dict()
    data.update(
        name="Roteiro teste",
        company_context="Consultoria de patrimônio para famílias.",
        icp="Famílias com imóveis em mais de um estado.",
    )
    data["stages"]["problem"]["objectives"] = [
        "Identificar a principal dificuldade",
        "Saber há quanto tempo isso acontece",
    ]
    data.update(overrides)
    return data


@pytest.fixture
def script() -> SpinScript:
    return SpinScript.from_dict(script_dict())


# --- validação do roteiro -------------------------------------------------------


def test_roteiro_valido_ida_e_volta(script):
    again = SpinScript.from_dict(script.to_dict())
    assert again == script
    assert set(script.stages) == set(Stage)


def test_normaliza_espacos_e_ignora_linhas_vazias():
    data = script_dict(name="  Roteiro   A  ")
    data["stages"]["situation"]["questions"] = ["  Como   vocês fazem? ", "", "   "]
    parsed = SpinScript.from_dict(data)
    assert parsed.name == "Roteiro A"
    assert parsed.stages[Stage.SITUATION].questions == ("Como vocês fazem?",)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.update(name=""), "nome"),
        (lambda d: d.update(company_context="  "), "contexto da empresa"),
        (lambda d: d["stages"].pop("implication"), "falta a etapa Implicação"),
        (lambda d: d["stages"].update(extra={}), "etapa desconhecida"),
        (lambda d: d["stages"]["problem"].update(objectives=[]), "pelo menos um objetivo"),
        (lambda d: d["stages"]["problem"].update(objectives="texto"), "lista de textos"),
        (lambda d: d["stages"]["problem"].update(objectives=[1]), "precisam ser texto"),
        (lambda d: d["stages"]["situation"].update(objectives=["x" * 301]), "até 300"),
        (
            lambda d: d["stages"]["situation"].update(
                questions=[f"p{i}" for i in range(MAX_ITEMS_PER_LIST + 1)]
            ),
            "no máximo",
        ),
        (lambda d: d.update(objection_handlers=[{"objection": "caro"}]), "objeção e a resposta"),
        (lambda d: d.update(objection_handlers="x"), "esperado uma lista"),
        (lambda d: d.update(stages=None), "quatro etapas"),
    ],
)
def test_roteiro_invalido_explica_o_erro(mutate, message):
    data = copy.deepcopy(script_dict())
    mutate(data)
    with pytest.raises(ScriptError, match=message):
        SpinScript.from_dict(data)


def test_objecao_totalmente_vazia_e_ignorada():
    parsed = SpinScript.from_dict(
        script_dict(
            objection_handlers=[
                {"objection": "", "response": ""},
                {"objection": "Está caro", "response": "Entendo; posso mostrar o retorno?"},
            ]
        )
    )
    assert len(parsed.objection_handlers) == 1


# --- rastreador ----------------------------------------------------------------


def test_comeca_sem_cobertura_e_sugere_situacao(script):
    tracker = SpinTracker(script)
    assert tracker.next_focus() is Stage.SITUATION
    assert all(tracker.coverage(stage) == 0 for stage in STAGE_ORDER)
    assert tracker.summary()["complete"] is False


def test_aceita_qualquer_ordem(script):
    tracker = SpinTracker(script)
    tracker.record("problem", 1, "Os inventários demoram anos")
    tracker.record(Stage.SITUATION, 1, "Tem imóveis em SP e MG")
    tracker.record("implication", 1, "A família fica sem acesso aos bens")
    assert tracker.stages_touched_in_order == [
        Stage.PROBLEM,
        Stage.SITUATION,
        Stage.IMPLICATION,
    ]
    # O problema tem 2 objetivos: o foco volta para o que faltou nele.
    assert tracker.next_focus() is Stage.PROBLEM
    assert tracker.pending(Stage.PROBLEM) == ["Saber há quanto tempo isso acontece"]
    assert tracker.coverage(Stage.PROBLEM) == 0.5


def test_resposta_ao_agente_traz_o_proximo_foco(script):
    tracker = SpinTracker(script)
    message = tracker.record("situation", 1, "x")
    assert "Próximo foco sugerido: Problema" in message
    assert "Identificar a principal dificuldade" in message


def test_completa_todas_as_etapas(script):
    tracker = SpinTracker(script)
    for stage in STAGE_ORDER:
        for number in range(1, len(script.stages[stage].objectives) + 1):
            last = tracker.record(stage, number, f"nota {stage} {number}")
    assert "Todas as etapas foram cobertas" in last
    summary = tracker.summary()
    assert summary["complete"] is True
    assert summary["order"] == [s.value for s in STAGE_ORDER]
    assert summary["stages"]["problem"]["coverage"] == 1.0
    assert summary["stages"]["problem"]["notes"] == ["nota problem 1", "nota problem 2"]


def test_registrar_o_mesmo_objetivo_duas_vezes_nao_duplica_cobertura(script):
    tracker = SpinTracker(script)
    tracker.record("situation", 1, "primeira")
    tracker.record("situation", 1, "complemento")
    assert tracker.summary()["stages"]["situation"]["covered"] == [
        "Entender como o lead resolve isso hoje"
    ]
    assert tracker.summary()["stages"]["situation"]["notes"] == ["primeira", "complemento"]


@pytest.mark.parametrize(("stage", "objective"), [("budget", 1), ("problem", 0), ("problem", 3)])
def test_registro_invalido_e_recusado(script, stage, objective):
    with pytest.raises(ScriptError):
        SpinTracker(script).record(stage, objective, "x")


def test_nota_longa_e_cortada(script):
    tracker = SpinTracker(script)
    tracker.record("situation", 1, "a" * 2000)
    assert len(tracker.summary()["stages"]["situation"]["notes"][0]) == 500


def test_texto_de_progresso(script):
    tracker = SpinTracker(script)
    tracker.record("situation", 1, "x")
    text = tracker.progress_text()
    assert "- Situação: concluída" in text
    assert "- Problema: pendente: Identificar a principal dificuldade" in text


# --- instruções -------------------------------------------------------------------


def test_instrucoes_incluem_roteiro_identificacao_e_ferramenta():
    parsed = SpinScript.from_dict(
        script_dict(
            objection_handlers=[{"objection": "Está caro", "response": "Posso mostrar o retorno?"}],
            forbidden_topics=["promessa de rentabilidade"],
        )
    )
    text = build_instructions(
        parsed, agent_name="Ana", company_name="4P", tool_name="registrar_spin"
    )
    assert "inteligência artificial" in text
    assert "Nunca diga que é humano" in text
    assert "Consultoria de patrimônio" in text
    assert "Objetivo 2: Saber há quanto tempo isso acontece" in text
    assert "registrar_spin" in text
    assert "Está caro" in text
    assert "promessa de rentabilidade" in text
    assert "siga o fluxo do lead" in text
