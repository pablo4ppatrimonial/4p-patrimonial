from datetime import date

import pytest

from sdr_core.holidays_br import easter, holiday_name, holidays


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
    ],
)
def test_pascoa(year, expected):
    assert easter(year) == expected


def test_feriados_moveis_de_2026():
    assert holiday_name(date(2026, 2, 16)) == "Carnaval (segunda-feira)"
    assert holiday_name(date(2026, 2, 17)) == "Carnaval (terça-feira)"
    assert holiday_name(date(2026, 4, 3)) == "Sexta-feira Santa"
    assert holiday_name(date(2026, 6, 4)) == "Corpus Christi"


def test_feriados_fixos_incluem_consciencia_negra():
    assert holiday_name(date(2026, 11, 20)) == "Dia Nacional de Zumbi e da Consciência Negra"
    assert holiday_name(date(2026, 12, 25)) == "Natal"
    assert len(holidays(2026)) == 13


def test_dia_comum_nao_e_feriado():
    assert holiday_name(date(2026, 12, 15)) is None
