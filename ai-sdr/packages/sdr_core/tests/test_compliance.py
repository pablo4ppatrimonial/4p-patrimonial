from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from sdr_core.compliance import (
    DEFAULT_POLICY,
    BlockReason,
    CallFacts,
    CallingPolicy,
    PolicyError,
    evaluate,
    zones_for,
)

SP = ZoneInfo("America/Sao_Paulo")
SP_PHONE = "+5511987654321"
MANAUS_PHONE = "+5592987654321"
DDD_97_PHONE = "+5597987654321"
RECIFE_PHONE = "+5581987654321"


def at(*args, tz=SP) -> datetime:
    return datetime(*args, tzinfo=tz)


# Terça-feira, 15/12/2026, 10:00 em São Paulo: dia útil, dentro da janela.
TUESDAY_10 = at(2026, 12, 15, 10, 0)


def check(now=TUESDAY_10, policy=DEFAULT_POLICY, **facts):
    return evaluate(CallFacts(phone=facts.pop("phone", SP_PHONE), **facts), policy, now)


def test_ligacao_valida_passa():
    decision = check()
    assert decision.allowed
    assert decision.blocks == ()


def test_fatos_completos_e_validos_passam():
    decision = check(
        lead_status="new",
        has_legal_basis=True,
        subscription_status="active",
        minutes_remaining=100,
        active_calls=1,
        max_concurrent_calls=2,
        previous_attempts=[TUESDAY_10 - timedelta(days=1)],
    )
    assert decision.allowed


# --- telefone ---------------------------------------------------------------


def test_telefone_invalido():
    decision = check(phone="123")
    assert decision.reasons == (BlockReason.INVALID_PHONE,)
    assert decision.next_allowed_at is None


def test_numero_estrangeiro():
    decision = check(phone="+14155552671")
    assert decision.reasons == (BlockReason.FOREIGN_PHONE,)


# --- bloqueios permanentes ou que dependem de pessoas --------------------------


def test_lista_de_bloqueio():
    decision = check(suppressed_reason="opt_out")
    assert decision.reasons == (BlockReason.SUPPRESSED,)
    assert "opt_out" in decision.blocks[0].detail
    assert decision.next_allowed_at is None


@pytest.mark.parametrize(
    "status",
    ["opted_out", "calling", "qualified", "disqualified", "handed_off", "scheduled", "unreachable"],
)
def test_status_do_lead_que_nao_recebe_ligacao(status):
    assert check(lead_status=status).reasons == (BlockReason.LEAD_STATUS,)


@pytest.mark.parametrize("status", ["new", "queued", "contacted"])
def test_status_do_lead_que_recebe_ligacao(status):
    assert check(lead_status=status).allowed


def test_sem_base_legal():
    assert check(has_legal_basis=False).reasons == (BlockReason.NO_LEGAL_BASIS,)


def test_base_legal_nao_aplicavel_em_ligacao_de_teste():
    assert check(has_legal_basis=None).allowed


@pytest.mark.parametrize("status", ["past_due", "canceled"])
def test_assinatura_inativa(status):
    assert check(subscription_status=status).reasons == (BlockReason.NO_SUBSCRIPTION,)


@pytest.mark.parametrize("remaining", [0, 0.5, -10])
def test_sem_minutos(remaining):
    assert check(minutes_remaining=remaining).reasons == (BlockReason.NO_MINUTES,)


def test_limite_de_ligacoes_simultaneas():
    decision = check(active_calls=3, max_concurrent_calls=3)
    assert decision.reasons == (BlockReason.CONCURRENCY,)
    assert decision.next_allowed_at is None


def test_varios_bloqueios_sao_todos_informados():
    decision = check(
        now=at(2026, 12, 15, 22, 0),
        suppressed_reason="complaint",
        has_legal_basis=False,
        minutes_remaining=0,
    )
    assert set(decision.reasons) == {
        BlockReason.SUPPRESSED,
        BlockReason.NO_LEGAL_BASIS,
        BlockReason.NO_MINUTES,
        BlockReason.OUTSIDE_WINDOW,
    }
    # Há bloqueio que o relógio não resolve: não sugere horário.
    assert decision.next_allowed_at is None


# --- tentativas ----------------------------------------------------------------


def test_limite_total_de_tentativas():
    attempts = [TUESDAY_10 - timedelta(days=d) for d in (1, 2, 3, 4)]
    decision = check(previous_attempts=attempts)
    assert decision.reasons == (BlockReason.MAX_ATTEMPTS,)
    assert decision.next_allowed_at is None


def test_intervalo_minimo_entre_tentativas():
    decision = check(previous_attempts=[TUESDAY_10 - timedelta(minutes=30)])
    assert decision.reasons == (BlockReason.MIN_INTERVAL,)
    assert decision.next_allowed_at == (TUESDAY_10 + timedelta(minutes=90)).astimezone(UTC)


def test_intervalo_cumprido_libera():
    assert check(previous_attempts=[TUESDAY_10 - timedelta(minutes=120)]).allowed


def test_limite_de_tentativas_por_dia():
    attempts = [at(2026, 12, 15, 9, 0), at(2026, 12, 15, 6, 0, tz=UTC)]  # 03:00 local
    decision = check(now=at(2026, 12, 15, 13, 0), previous_attempts=attempts)
    assert decision.reasons == (BlockReason.DAILY_ATTEMPTS,)
    # Próximo dia útil às 09:00 em São Paulo.
    assert decision.next_allowed_at == at(2026, 12, 16, 9, 0).astimezone(UTC)


def test_tentativas_contam_pelo_dia_local_do_lead():
    # 01:00 UTC de quarta = 22:00 de terça em São Paulo: conta como terça.
    attempts = [at(2026, 12, 15, 9, 0), at(2026, 12, 16, 1, 0, tz=UTC)]
    decision = check(now=at(2026, 12, 16, 10, 0), previous_attempts=attempts)
    assert decision.allowed


def test_tentativa_sem_fuso_e_erro_de_programacao():
    with pytest.raises(ValueError, match="fuso"):
        check(previous_attempts=[datetime(2026, 12, 14, 10, 0)])


def test_agora_sem_fuso_e_erro_de_programacao():
    with pytest.raises(ValueError, match="fuso"):
        evaluate(CallFacts(phone=SP_PHONE), DEFAULT_POLICY, datetime(2026, 12, 15, 10))


# --- horário e feriados --------------------------------------------------------


def test_antes_da_janela():
    decision = check(now=at(2026, 12, 15, 8, 30))
    assert decision.reasons == (BlockReason.OUTSIDE_WINDOW,)
    assert decision.next_allowed_at == at(2026, 12, 15, 9, 0).astimezone(UTC)


def test_nao_comeca_nos_ultimos_10_minutos_da_janela():
    assert check(now=at(2026, 12, 15, 19, 49)).allowed
    decision = check(now=at(2026, 12, 15, 19, 55))
    assert decision.reasons == (BlockReason.OUTSIDE_WINDOW,)
    assert decision.next_allowed_at == at(2026, 12, 16, 9, 0).astimezone(UTC)


def test_sabado_tem_janela_curta_e_domingo_nao_tem():
    assert check(now=at(2026, 12, 19, 11, 0)).allowed  # sábado
    saturday_late = check(now=at(2026, 12, 19, 15, 0))
    assert saturday_late.reasons == (BlockReason.OUTSIDE_WINDOW,)
    # Pula o domingo: segunda 21/12 às 09:00.
    assert saturday_late.next_allowed_at == at(2026, 12, 21, 9, 0).astimezone(UTC)


def test_feriado_bloqueia_e_aponta_o_proximo_dia_util():
    # Natal de 2026 cai numa sexta; sábado 26/12 às 10:00 é o próximo horário.
    decision = check(now=at(2026, 12, 25, 10, 0))
    assert decision.reasons == (BlockReason.HOLIDAY,)
    assert "Natal" in decision.blocks[0].detail
    assert decision.next_allowed_at == at(2026, 12, 26, 10, 0).astimezone(UTC)


def test_politica_pode_permitir_feriado():
    policy = CallingPolicy(windows=DEFAULT_POLICY.windows, skip_holidays=False)
    assert check(now=at(2026, 12, 25, 10, 0), policy=policy).allowed


def test_horario_e_o_do_lead_nao_o_do_servidor():
    # 09:30 em São Paulo = 08:30 em Manaus: ainda fora da janela lá.
    now = at(2026, 12, 15, 9, 30)
    decision = check(now=now, phone=MANAUS_PHONE)
    assert decision.reasons == (BlockReason.OUTSIDE_WINDOW,)
    assert decision.next_allowed_at == at(2026, 12, 15, 9, 0, tz=ZoneInfo("America/Manaus"))


def test_ddd_com_dois_fusos_exige_janela_nos_dois():
    assert [z.key for z in zones_for(DDD_97_PHONE)] == ["America/Manaus", "America/Eirunepe"]
    # 10:30 em São Paulo = 09:30 em Manaus, 08:30 em Eirunepé: bloqueado.
    decision = check(now=at(2026, 12, 15, 10, 30), phone=DDD_97_PHONE)
    assert decision.reasons == (BlockReason.OUTSIDE_WINDOW,)
    eirunepe_9 = at(2026, 12, 15, 9, 0, tz=ZoneInfo("America/Eirunepe"))
    assert decision.next_allowed_at == eirunepe_9.astimezone(UTC)


def test_ddd_81_considera_fernando_de_noronha():
    # 19:45 em Recife = 20:45 em Noronha: fora da janela lá.
    decision = check(
        now=at(2026, 12, 15, 19, 45, tz=ZoneInfo("America/Recife")), phone=RECIFE_PHONE
    )
    assert decision.reasons == (BlockReason.OUTSIDE_WINDOW,)


def test_combina_intervalo_e_janela():
    # Última tentativa às 18:30; +120 min = 20:30, já fora da janela -> amanhã 09:00.
    decision = check(now=at(2026, 12, 15, 19, 0), previous_attempts=[at(2026, 12, 15, 18, 30)])
    assert decision.reasons == (BlockReason.MIN_INTERVAL,)
    assert decision.next_allowed_at == at(2026, 12, 16, 9, 0).astimezone(UTC)


# --- política vinda do banco ------------------------------------------------------


def test_politica_do_banco():
    policy = CallingPolicy.from_db(
        {"mon": [["09:00", "12:00"], ["14:00", "18:00"]], "wed": [["10:00", "16:00"]]},
        skip_holidays=True,
        max_attempts=3,
        min_interval_minutes=60,
        max_attempts_per_day=1,
    )
    assert policy.windows[0] == ((time(9), time(12)), (time(14), time(18)))
    # Terça não tem janela: próxima é quarta às 10:00.
    decision = check(policy=policy)
    assert decision.reasons == (BlockReason.OUTSIDE_WINDOW,)
    assert decision.next_allowed_at == at(2026, 12, 16, 10, 0).astimezone(UTC)


@pytest.mark.parametrize(
    ("windows", "kwargs", "message"),
    [
        ({"seg": [["09:00", "18:00"]]}, {}, "dia desconhecido"),
        ({"mon": [["9h", "18h"]]}, {}, "horário inválido"),
        ({"mon": [["18:00", "09:00"]]}, {}, "começar antes"),
        ({"mon": [["07:00", "12:00"]]}, {}, "08:00 e 21:00"),
        ({"mon": [["09:00", "22:00"]]}, {}, "08:00 e 21:00"),
        ({}, {}, "nenhuma janela"),
        ({"mon": [["09:00", "18:00"]]}, {"min_interval_minutes": 10}, "30 minutos"),
        ({"mon": [["09:00", "18:00"]]}, {"max_attempts": 0}, "max_attempts"),
    ],
)
def test_politica_invalida_e_recusada(windows, kwargs, message):
    params = {
        "skip_holidays": True,
        "max_attempts": 4,
        "min_interval_minutes": 120,
        "max_attempts_per_day": 2,
        **kwargs,
    }
    with pytest.raises(PolicyError, match=message):
        CallingPolicy.from_db(windows, **params)
