"""Roteiro SPIN (Situação, Problema, Implicação, Necessidade de solução) e rastreador. Sem I/O.

O roteiro é configurado por empresa (sdr.spin_scripts). Durante a ligação, o agente
registra cada objetivo que cumpriu, em qualquer ordem; o rastreador guarda a cobertura,
sugere o próximo foco e gera o resumo que vai para sdr.call_analyses.spin.

Ordem: o SPIN tem uma sequência natural (S → P → I → N), mas a conversa não é
um formulário. O rastreador aceita registros em qualquer etapa e só usa a ordem para
SUGERIR o próximo foco.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Stage(StrEnum):
    SITUATION = "situation"
    PROBLEM = "problem"
    IMPLICATION = "implication"
    NEED_PAYOFF = "need_payoff"


STAGE_ORDER: tuple[Stage, ...] = tuple(Stage)

STAGE_LABELS: dict[Stage, str] = {
    Stage.SITUATION: "Situação",
    Stage.PROBLEM: "Problema",
    Stage.IMPLICATION: "Implicação",
    Stage.NEED_PAYOFF: "Necessidade de solução",
}

STAGE_PURPOSE: dict[Stage, str] = {
    Stage.SITUATION: "entender o contexto atual do lead",
    Stage.PROBLEM: "descobrir dificuldades e insatisfações",
    Stage.IMPLICATION: "explorar as consequências desses problemas",
    Stage.NEED_PAYOFF: "fazer o lead dizer o valor de resolver",
}

# Limites: o roteiro vira parte do prompt de cada turno (custo e latência).
MAX_NAME = 120
MAX_CONTEXT = 4000
MAX_ITEM = 300
MAX_ITEMS_PER_LIST = 10
MAX_OBJECTIONS = 15
MAX_FORBIDDEN = 20
MAX_NOTE = 500


class ScriptError(ValueError):
    """Roteiro inválido. A mensagem diz o que corrigir, em português."""


def _clean_list(raw: Any, what: str, limit: int) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list | tuple):
        raise ScriptError(f"{what}: esperado uma lista de textos")
    items: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise ScriptError(f"{what}: todos os itens precisam ser texto")
        text = " ".join(item.split())
        if not text:
            continue
        if len(text) > MAX_ITEM:
            raise ScriptError(f"{what}: cada item pode ter até {MAX_ITEM} caracteres")
        items.append(text)
    if len(items) > limit:
        raise ScriptError(f"{what}: no máximo {limit} itens")
    return tuple(items)


@dataclass(frozen=True, slots=True)
class StageSpec:
    objectives: tuple[str, ...]
    questions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Objection:
    objection: str
    response: str


@dataclass(frozen=True, slots=True)
class SpinScript:
    name: str
    company_context: str
    stages: Mapping[Stage, StageSpec]
    icp: str | None = None
    objection_handlers: tuple[Objection, ...] = ()
    forbidden_topics: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SpinScript":
        """Valida e normaliza o formato salvo no banco e recebido pela API."""
        name = " ".join(str(data.get("name") or "").split())
        if not name:
            raise ScriptError("dê um nome ao roteiro")
        if len(name) > MAX_NAME:
            raise ScriptError(f"o nome pode ter até {MAX_NAME} caracteres")
        context = str(data.get("company_context") or "").strip()
        if not context:
            raise ScriptError("descreva a empresa e a oferta (contexto da empresa)")
        if len(context) > MAX_CONTEXT:
            raise ScriptError(f"o contexto da empresa pode ter até {MAX_CONTEXT} caracteres")
        icp = str(data.get("icp") or "").strip() or None
        if icp and len(icp) > MAX_CONTEXT:
            raise ScriptError(f"o perfil de cliente ideal pode ter até {MAX_CONTEXT} caracteres")

        raw_stages = data.get("stages")
        if not isinstance(raw_stages, Mapping):
            raise ScriptError("o roteiro precisa das quatro etapas SPIN")
        unknown = set(raw_stages) - {stage.value for stage in Stage}
        if unknown:
            raise ScriptError(f"etapa desconhecida: {sorted(unknown)[0]}")
        stages: dict[Stage, StageSpec] = {}
        for stage in STAGE_ORDER:
            raw = raw_stages.get(stage.value)
            label = STAGE_LABELS[stage]
            if not isinstance(raw, Mapping):
                raise ScriptError(f"falta a etapa {label}")
            objectives = _clean_list(
                raw.get("objectives"), f"{label}, objetivos", MAX_ITEMS_PER_LIST
            )
            if not objectives:
                raise ScriptError(f"a etapa {label} precisa de pelo menos um objetivo")
            questions = _clean_list(raw.get("questions"), f"{label}, perguntas", MAX_ITEMS_PER_LIST)
            stages[stage] = StageSpec(objectives=objectives, questions=questions)

        raw_objections = data.get("objection_handlers") or []
        if not isinstance(raw_objections, list):
            raise ScriptError("objeções: esperado uma lista")
        if len(raw_objections) > MAX_OBJECTIONS:
            raise ScriptError(f"objeções: no máximo {MAX_OBJECTIONS}")
        objections: list[Objection] = []
        for item in raw_objections:
            if not isinstance(item, Mapping):
                raise ScriptError("objeções: cada item precisa de objeção e resposta")
            objection = " ".join(str(item.get("objection") or "").split())
            response = " ".join(str(item.get("response") or "").split())
            if not objection and not response:
                continue
            if not objection or not response:
                raise ScriptError("objeções: preencha a objeção e a resposta")
            if len(objection) > MAX_ITEM or len(response) > MAX_ITEM:
                raise ScriptError(f"objeções: cada texto pode ter até {MAX_ITEM} caracteres")
            objections.append(Objection(objection, response))

        forbidden = _clean_list(data.get("forbidden_topics"), "temas proibidos", MAX_FORBIDDEN)
        return cls(
            name=name,
            company_context=context,
            icp=icp,
            stages=stages,
            objection_handlers=tuple(objections),
            forbidden_topics=forbidden,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "company_context": self.company_context,
            "icp": self.icp,
            "stages": {
                stage.value: {
                    "objectives": list(spec.objectives),
                    "questions": list(spec.questions),
                }
                for stage, spec in self.stages.items()
            },
            "objection_handlers": [
                {"objection": o.objection, "response": o.response} for o in self.objection_handlers
            ],
            "forbidden_topics": list(self.forbidden_topics),
        }


@dataclass(slots=True)
class _StageProgress:
    covered: set[int] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)


class SpinTracker:
    """Cobertura do roteiro numa ligação. Aceita registros em qualquer ordem."""

    def __init__(self, script: SpinScript) -> None:
        self.script = script
        self._progress = {stage: _StageProgress() for stage in STAGE_ORDER}
        self._sequence: list[Stage] = []

    def record(self, stage: Stage | str, objective: int, note: str = "") -> str:
        """Marca um objetivo (numerado a partir de 1) como cumprido, com o que o lead disse.

        Devolve uma frase curta para o agente: o que foi registrado e o próximo foco.
        Levanta ScriptError para etapa ou objetivo inexistente.
        """
        try:
            stage = Stage(stage)
        except ValueError as exc:
            raise ScriptError(f"etapa desconhecida: {stage}") from exc
        objectives = self.script.stages[stage].objectives
        if not 1 <= objective <= len(objectives):
            raise ScriptError(
                f"a etapa {STAGE_LABELS[stage]} tem objetivos de 1 a {len(objectives)}"
            )
        progress = self._progress[stage]
        progress.covered.add(objective - 1)
        clean = " ".join(note.split())[:MAX_NOTE]
        if clean:
            progress.notes.append(clean)
        self._sequence.append(stage)
        focus = self.next_focus()
        if focus is None:
            return "Registrado. Todas as etapas foram cobertas; encaminhe o fechamento."
        pending = self.pending(focus)
        return f"Registrado. Próximo foco sugerido: {STAGE_LABELS[focus]}, {pending[0]}."

    def is_complete(self, stage: Stage) -> bool:
        return len(self._progress[stage].covered) == len(self.script.stages[stage].objectives)

    def coverage(self, stage: Stage) -> float:
        total = len(self.script.stages[stage].objectives)
        return len(self._progress[stage].covered) / total

    def pending(self, stage: Stage) -> list[str]:
        covered = self._progress[stage].covered
        return [
            text
            for index, text in enumerate(self.script.stages[stage].objectives)
            if index not in covered
        ]

    def next_focus(self) -> Stage | None:
        """Primeira etapa, na ordem natural, com objetivo pendente."""
        return next((stage for stage in STAGE_ORDER if not self.is_complete(stage)), None)

    @property
    def stages_touched_in_order(self) -> list[Stage]:
        """Etapas na ordem em que foram registradas pela primeira vez."""
        seen: list[Stage] = []
        for stage in self._sequence:
            if stage not in seen:
                seen.append(stage)
        return seen

    def summary(self) -> dict[str, Any]:
        """Formato de sdr.call_analyses.spin."""
        return {
            "stages": {
                stage.value: {
                    "covered": [
                        self.script.stages[stage].objectives[i]
                        for i in sorted(self._progress[stage].covered)
                    ],
                    "pending": self.pending(stage),
                    "coverage": round(self.coverage(stage), 2),
                    "notes": list(self._progress[stage].notes),
                }
                for stage in STAGE_ORDER
            },
            "order": [stage.value for stage in self.stages_touched_in_order],
            "complete": self.next_focus() is None,
        }

    def progress_text(self) -> str:
        """Situação atual em uma linha por etapa, para o agente."""
        lines = []
        for stage in STAGE_ORDER:
            pending = self.pending(stage)
            state = "concluída" if not pending else "pendente: " + "; ".join(pending)
            lines.append(f"- {STAGE_LABELS[stage]}: {state}")
        return "\n".join(lines)


def build_instructions(
    script: SpinScript, *, agent_name: str, company_name: str, tool_name: str
) -> str:
    """Instruções do agente a partir do roteiro. Fixas durante a ligação (cache do prompt)."""
    parts = [
        f"Você é {agent_name}, assistente de voz com inteligência artificial da "
        f"{company_name}, numa ligação telefônica com um lead que pediu contato.",
        "Fale português do Brasil, em frases curtas e naturais, no máximo duas por vez. "
        "Tudo o que você escrever será falado: nada de listas, marcadores ou emojis.",
        "Nunca diga que é humano. Se perguntarem, confirme que é uma inteligência artificial.",
        "Se a pessoa pedir para não receber mais ligações, respeite na hora, sem insistir.",
        "",
        "Sobre a empresa e a oferta:",
        script.company_context,
    ]
    if script.icp:
        parts += ["", "Perfil de cliente ideal:", script.icp]
    parts += [
        "",
        "Conduza a conversa com o método SPIN. A ordem natural é Situação, Problema, "
        "Implicação e Necessidade de solução, mas siga o fluxo do lead: se ele já trouxer "
        "um problema, explore-o, e volte ao que faltou depois. Uma pergunta por vez.",
        "",
    ]
    for stage in STAGE_ORDER:
        spec = script.stages[stage]
        parts.append(f"{STAGE_LABELS[stage]} ({stage.value}): {STAGE_PURPOSE[stage]}.")
        for number, objective in enumerate(spec.objectives, start=1):
            parts.append(f"  Objetivo {number}: {objective}")
        if spec.questions:
            parts.append("  Perguntas de referência (adapte, não leia):")
            parts += [f"  - {question}" for question in spec.questions]
    parts += [
        "",
        f"Sempre que o lead der uma resposta que cumpre um objetivo, chame a ferramenta "
        f"{tool_name} com a etapa, o número do objetivo e um resumo curto do que ele disse. "
        "A ferramenta responde com o próximo foco sugerido. Não diga ao lead que está "
        "registrando nada.",
    ]
    if script.objection_handlers:
        parts += ["", "Objeções comuns e como responder:"]
        parts += [
            f"- Se disser: {o.objection} — responda: {o.response}"
            for o in script.objection_handlers
        ]
    if script.forbidden_topics:
        parts += ["", "Nunca fale sobre:"]
        parts += [f"- {topic}" for topic in script.forbidden_topics]
    return "\n".join(parts)


def example_script_dict() -> dict[str, Any]:
    """Modelo inicial para o editor: textos genéricos para a empresa substituir."""
    return {
        "name": "",
        "company_context": "",
        "icp": "",
        "stages": {
            Stage.SITUATION.value: {
                "objectives": ["Entender como o lead resolve isso hoje"],
                "questions": ["Como vocês fazem isso hoje?"],
            },
            Stage.PROBLEM.value: {
                "objectives": ["Identificar a principal dificuldade"],
                "questions": ["O que mais incomoda no jeito atual?"],
            },
            Stage.IMPLICATION.value: {
                "objectives": ["Entender o impacto da dificuldade"],
                "questions": ["O que acontece quando isso dá errado?"],
            },
            Stage.NEED_PAYOFF.value: {
                "objectives": ["Fazer o lead dizer o valor de resolver"],
                "questions": ["Se isso estivesse resolvido, o que mudaria para você?"],
            },
        },
        "objection_handlers": [],
        "forbidden_topics": [],
    }
