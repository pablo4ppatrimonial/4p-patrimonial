"""Regras de compliance que decidem se uma ligação pode sair agora. Sem I/O.

Quem chama junta os fatos (lista de bloqueio, status do lead, base legal, tentativas,
assinatura, minutos, chamadas em curso) e a política da empresa; `evaluate` devolve
TODOS os bloqueios encontrados, não só o primeiro, e, quando o único impedimento é o
relógio, o próximo instante em que a ligação seria permitida.

Fatos com valor None significam "não se aplica" (ex.: ligação de teste do time, sem
lead nem assinatura). Detalhes e premissas em docs/compliance.md.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from sdr_core.holidays_br import holiday_name
from sdr_core.phone import InvalidPhoneError, normalize_phone

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# Fuso pelo DDD. DDDs que cobrem mais de um fuso listam todos: a ligação só sai se
# estiver dentro da janela em TODOS eles (regra conservadora).
_DDD_ZONES: dict[str, tuple[str, ...]] = {
    "68": ("America/Rio_Branco",),
    "69": ("America/Porto_Velho",),
    "95": ("America/Boa_Vista",),
    "92": ("America/Manaus",),
    "97": ("America/Manaus", "America/Eirunepe"),
    "65": ("America/Cuiaba",),
    "66": ("America/Cuiaba",),
    "67": ("America/Campo_Grande",),
    # Recife e Fernando de Noronha (UTC-2) compartilham o 81.
    "81": ("America/Recife", "America/Noronha"),
}
_DEFAULT_ZONES = ("America/Sao_Paulo",)

# Não começa ligação nos últimos minutos da janela: ela não pode invadir o horário proibido.
END_OF_WINDOW_MARGIN = timedelta(minutes=10)

CALLABLE_LEAD_STATUSES = frozenset({"new", "queued", "contacted"})
ACTIVE_SUBSCRIPTION_STATUSES = frozenset({"trialing", "active"})

_SEARCH_DAYS = 16  # cobre feriados emendados com fim de semana


class BlockReason(StrEnum):
    INVALID_PHONE = "invalid_phone"
    FOREIGN_PHONE = "foreign_phone"
    SUPPRESSED = "suppressed"
    LEAD_STATUS = "lead_status"
    NO_LEGAL_BASIS = "no_legal_basis"
    NO_SUBSCRIPTION = "no_subscription"
    NO_MINUTES = "no_minutes"
    CONCURRENCY = "concurrency"
    MAX_ATTEMPTS = "max_attempts"
    DAILY_ATTEMPTS = "daily_attempts"
    MIN_INTERVAL = "min_interval"
    HOLIDAY = "holiday"
    OUTSIDE_WINDOW = "outside_window"


# Bloqueios que só o relógio resolve: com eles dá para calcular quando ligar.
TIME_BLOCKS = frozenset(
    {
        BlockReason.DAILY_ATTEMPTS,
        BlockReason.MIN_INTERVAL,
        BlockReason.HOLIDAY,
        BlockReason.OUTSIDE_WINDOW,
    }
)


class PolicyError(ValueError):
    """Política de ligação mal configurada."""


@dataclass(frozen=True, slots=True)
class CallingPolicy:
    # Índice do dia (0 = segunda) -> intervalos [início, fim) no horário local do lead.
    windows: Mapping[int, tuple[tuple[time, time], ...]]
    skip_holidays: bool = True
    max_attempts: int = 4
    min_interval: timedelta = timedelta(minutes=120)
    max_attempts_per_day: int = 2

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 10:
            raise PolicyError("max_attempts deve estar entre 1 e 10")
        if not 1 <= self.max_attempts_per_day <= 5:
            raise PolicyError("max_attempts_per_day deve estar entre 1 e 5")
        if self.min_interval < timedelta(minutes=30):
            raise PolicyError("o intervalo mínimo entre tentativas é de 30 minutos")
        if not any(self.windows.values()):
            raise PolicyError("a política não tem nenhuma janela de horário")
        for intervals in self.windows.values():
            for start, end in intervals:
                if not start < end:
                    raise PolicyError("cada janela precisa começar antes de terminar")
                if end > time(21, 0) or start < time(8, 0):
                    raise PolicyError("janelas precisam ficar entre 08:00 e 21:00")

    @classmethod
    def from_db(
        cls,
        windows: Mapping[str, Sequence[Sequence[str]]],
        *,
        skip_holidays: bool,
        max_attempts: int,
        min_interval_minutes: int,
        max_attempts_per_day: int,
    ) -> "CallingPolicy":
        """Lê o formato de sdr.calling_policies: {"mon": [["09:00","20:00"]], ...}."""
        parsed: dict[int, tuple[tuple[time, time], ...]] = {}
        for key, intervals in windows.items():
            if key not in WEEKDAYS:
                raise PolicyError(f"dia desconhecido na janela: {key!r}")
            try:
                parsed[WEEKDAYS.index(key)] = tuple(
                    (time.fromisoformat(start), time.fromisoformat(end)) for start, end in intervals
                )
            except (TypeError, ValueError) as exc:
                raise PolicyError(f"horário inválido na janela de {key}") from exc
        return cls(
            windows=parsed,
            skip_holidays=skip_holidays,
            max_attempts=max_attempts,
            min_interval=timedelta(minutes=min_interval_minutes),
            max_attempts_per_day=max_attempts_per_day,
        )


_WEEKDAY_WINDOW = ((time(9, 0), time(20, 0)),)

# Padrão conservador: dias úteis 09:00–20:00, sábado 10:00–14:00, sem domingos e feriados.
DEFAULT_POLICY = CallingPolicy(
    windows={
        0: _WEEKDAY_WINDOW,
        1: _WEEKDAY_WINDOW,
        2: _WEEKDAY_WINDOW,
        3: _WEEKDAY_WINDOW,
        4: _WEEKDAY_WINDOW,
        5: ((time(10, 0), time(14, 0)),),
    }
)


@dataclass(frozen=True, slots=True)
class CallFacts:
    phone: str
    suppressed_reason: str | None = None
    lead_status: str | None = None
    has_legal_basis: bool | None = None
    subscription_status: str | None = None
    minutes_remaining: float | None = None
    active_calls: int = 0
    max_concurrent_calls: int | None = None
    # Início das tentativas anteriores de ligação para este lead (com fuso).
    previous_attempts: Sequence[datetime] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class Block:
    reason: BlockReason
    detail: str


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    blocks: tuple[Block, ...]
    # Preenchido só quando todos os bloqueios são de horário.
    next_allowed_at: datetime | None = None

    @property
    def reasons(self) -> tuple[BlockReason, ...]:
        return tuple(block.reason for block in self.blocks)


def zones_for(phone_e164: str) -> tuple[ZoneInfo, ...]:
    ddd = phone_e164[3:5]
    return tuple(ZoneInfo(name) for name in _DDD_ZONES.get(ddd, _DEFAULT_ZONES))


def _in_window(moment: datetime, zones: Sequence[ZoneInfo], policy: CallingPolicy) -> bool:
    for zone in zones:
        local = moment.astimezone(zone)
        if policy.skip_holidays and holiday_name(local.date()):
            return False
        now_time = local.time()
        latest = (datetime.combine(local.date(), now_time) + END_OF_WINDOW_MARGIN).time()
        crosses_midnight = latest < now_time
        if crosses_midnight or not any(
            start <= now_time and latest <= end
            for start, end in policy.windows.get(local.weekday(), ())
        ):
            return False
    return True


def next_window_start(
    after: datetime, zones: Sequence[ZoneInfo], policy: CallingPolicy
) -> datetime | None:
    """Primeiro instante >= `after` dentro da janela em todos os fusos (ou None)."""
    candidates = {after}
    for zone in zones:
        first_day = after.astimezone(zone).date()
        for offset in range(_SEARCH_DAYS):
            day = first_day + timedelta(days=offset)
            for start, _end in policy.windows.get(day.weekday(), ()):
                moment = datetime.combine(day, start, tzinfo=zone)
                if moment >= after:
                    candidates.add(moment)
    for moment in sorted(candidates):
        if _in_window(moment, zones, policy):
            return moment.astimezone(UTC)
    return None


def _local_day(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


def evaluate(facts: CallFacts, policy: CallingPolicy, now: datetime) -> Decision:
    if now.tzinfo is None:
        raise ValueError("now precisa ter fuso horário")
    blocks: list[Block] = []

    try:
        phone = normalize_phone(facts.phone)
    except InvalidPhoneError:
        return Decision(False, (Block(BlockReason.INVALID_PHONE, "telefone inválido"),))
    if phone.country_code != 55:
        return Decision(
            False, (Block(BlockReason.FOREIGN_PHONE, "só ligamos para números do Brasil"),)
        )
    zones = zones_for(phone.e164)

    if facts.suppressed_reason is not None:
        blocks.append(
            Block(
                BlockReason.SUPPRESSED, f"número na lista de bloqueio ({facts.suppressed_reason})"
            )
        )
    if facts.lead_status is not None and facts.lead_status not in CALLABLE_LEAD_STATUSES:
        blocks.append(
            Block(
                BlockReason.LEAD_STATUS, f"lead com status {facts.lead_status!r} não recebe ligação"
            )
        )
    if facts.has_legal_basis is False:
        blocks.append(
            Block(BlockReason.NO_LEGAL_BASIS, "lead sem base legal registrada (ou revogada)")
        )
    if (
        facts.subscription_status is not None
        and facts.subscription_status not in ACTIVE_SUBSCRIPTION_STATUSES
    ):
        blocks.append(
            Block(BlockReason.NO_SUBSCRIPTION, f"assinatura {facts.subscription_status!r}")
        )
    if facts.minutes_remaining is not None and facts.minutes_remaining < 1:
        blocks.append(Block(BlockReason.NO_MINUTES, "sem minutos disponíveis no período"))
    if facts.max_concurrent_calls is not None and facts.active_calls >= facts.max_concurrent_calls:
        blocks.append(
            Block(
                BlockReason.CONCURRENCY,
                f"limite de {facts.max_concurrent_calls} ligações simultâneas atingido",
            )
        )

    attempts = sorted(facts.previous_attempts)
    if any(attempt.tzinfo is None for attempt in attempts):
        raise ValueError("tentativas anteriores precisam ter fuso horário")
    earliest = now
    if len(attempts) >= policy.max_attempts:
        blocks.append(
            Block(BlockReason.MAX_ATTEMPTS, f"limite de {policy.max_attempts} tentativas atingido")
        )
    if attempts:
        retry_at = attempts[-1] + policy.min_interval
        if retry_at > now:
            minutes = int(policy.min_interval.total_seconds() // 60)
            blocks.append(
                Block(
                    BlockReason.MIN_INTERVAL, f"intervalo mínimo de {minutes} min entre tentativas"
                )
            )
            earliest = max(earliest, retry_at)
    main_zone = zones[0]
    today = _local_day(now, main_zone)
    today_count = sum(1 for attempt in attempts if _local_day(attempt, main_zone) == today)
    if today_count >= policy.max_attempts_per_day:
        blocks.append(
            Block(
                BlockReason.DAILY_ATTEMPTS,
                f"limite de {policy.max_attempts_per_day} tentativas por dia atingido",
            )
        )
        tomorrow = datetime.combine(today + timedelta(days=1), time(0, 0), tzinfo=main_zone)
        earliest = max(earliest, tomorrow)

    if not _in_window(now, zones, policy):
        holiday = next(
            (
                name
                for zone in zones
                if policy.skip_holidays and (name := holiday_name(_local_day(now, zone)))
            ),
            None,
        )
        if holiday:
            blocks.append(Block(BlockReason.HOLIDAY, f"feriado: {holiday}"))
        else:
            blocks.append(Block(BlockReason.OUTSIDE_WINDOW, "fora da janela de horário permitida"))

    if not blocks:
        return Decision(True, ())
    next_allowed_at = None
    if all(block.reason in TIME_BLOCKS for block in blocks):
        next_allowed_at = next_window_start(earliest, zones, policy)
    return Decision(False, tuple(blocks), next_allowed_at)
