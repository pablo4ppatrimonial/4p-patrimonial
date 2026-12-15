"""Feriados nacionais do Brasil, calculados (sem depender de serviço externo).

Inclui os feriados nacionais fixos, a Sexta-feira Santa e, por cautela, o Carnaval
(segunda e terça) e Corpus Christi, que são ponto facultativo mas param boa parte do
país. Feriados estaduais e municipais NÃO estão aqui: ver docs/compliance.md.
"""

from datetime import date, timedelta
from functools import lru_cache

# (mês, dia, nome). 20/11 é feriado nacional desde a Lei 14.759/2023.
_FIXED = (
    (1, 1, "Confraternização Universal"),
    (4, 21, "Tiradentes"),
    (5, 1, "Dia do Trabalho"),
    (9, 7, "Independência do Brasil"),
    (10, 12, "Nossa Senhora Aparecida"),
    (11, 2, "Finados"),
    (11, 15, "Proclamação da República"),
    (11, 20, "Dia Nacional de Zumbi e da Consciência Negra"),
    (12, 25, "Natal"),
)


def easter(year: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher, calendário gregoriano)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=64)
def holidays(year: int) -> dict[date, str]:
    result = {date(year, month, day): name for month, day, name in _FIXED}
    sunday = easter(year)
    result[sunday - timedelta(days=48)] = "Carnaval (segunda-feira)"
    result[sunday - timedelta(days=47)] = "Carnaval (terça-feira)"
    result[sunday - timedelta(days=2)] = "Sexta-feira Santa"
    result[sunday + timedelta(days=60)] = "Corpus Christi"
    return result


def holiday_name(day: date) -> str | None:
    return holidays(day.year).get(day)
