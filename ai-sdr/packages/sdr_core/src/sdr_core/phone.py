"""Normalização de telefones para E.164.

Todo lead entra no sistema com o telefone em E.164 (+5511987654321). Isso é a base
da deduplicação, da lista de bloqueio e do discador: dois formatos do mesmo número
precisam virar a mesma string.
"""

from dataclasses import dataclass
from enum import StrEnum

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberType


class LineType(StrEnum):
    MOBILE = "mobile"
    FIXED_LINE = "fixed_line"
    OTHER = "other"


class InvalidPhoneError(ValueError):
    """O texto não é um telefone válido."""


@dataclass(frozen=True, slots=True)
class NormalizedPhone:
    e164: str
    country_code: int
    line_type: LineType


_LINE_TYPES = {
    PhoneNumberType.MOBILE: LineType.MOBILE,
    PhoneNumberType.FIXED_LINE: LineType.FIXED_LINE,
}


def normalize_phone(raw: str, default_region: str = "BR") -> NormalizedPhone:
    """Converte um telefone digitado livremente em E.164.

    Números sem código de país são interpretados na `default_region`.
    Levanta InvalidPhoneError se o número não for válido para o plano de numeração.
    """
    text = (raw or "").strip()
    if not text:
        raise InvalidPhoneError("telefone vazio")
    # Formulários brasileiros às vezes trazem "55" sem o "+".
    digits = "".join(ch for ch in text if ch.isdigit())
    if not text.startswith("+") and digits.startswith("55") and len(digits) in (12, 13):
        text = "+" + digits
    try:
        parsed = phonenumbers.parse(text, default_region)
    except NumberParseException as exc:
        raise InvalidPhoneError(f"telefone inválido: {exc}") from exc
    if not phonenumbers.is_valid_number(parsed):
        raise InvalidPhoneError("telefone inválido para o plano de numeração")
    number_type = phonenumbers.number_type(parsed)
    return NormalizedPhone(
        e164=phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164),
        country_code=parsed.country_code,
        line_type=_LINE_TYPES.get(number_type, LineType.OTHER),
    )
