import pytest

from sdr_core.phone import InvalidPhoneError, LineType, normalize_phone


@pytest.mark.parametrize(
    "raw",
    [
        "(11) 98765-4321",
        "11987654321",
        "+55 11 98765-4321",
        "5511987654321",
        "  +55 (11) 9 8765 4321 ",
    ],
)
def test_formatos_brasileiros_de_celular_viram_o_mesmo_e164(raw: str) -> None:
    result = normalize_phone(raw)
    assert result.e164 == "+5511987654321"
    assert result.country_code == 55
    assert result.line_type is LineType.MOBILE


def test_fixo_brasileiro() -> None:
    result = normalize_phone("(11) 3456-7890")
    assert result.e164 == "+551134567890"
    assert result.line_type is LineType.FIXED_LINE


def test_numero_internacional_mantem_o_pais() -> None:
    result = normalize_phone("+351 912 345 678")
    assert result.e164 == "+351912345678"
    assert result.country_code == 351


@pytest.mark.parametrize("raw", ["", "   ", "abc", "123", "(11) 1234", "+55 00 0000-0000"])
def test_entradas_invalidas_levantam_erro(raw: str) -> None:
    with pytest.raises(InvalidPhoneError):
        normalize_phone(raw)
