"""IBAN по ISO 13616 с проверкой mod 97. Для Беларуси: BY, 28 символов.

Структура BBAN в BY: 4 буквы кода банка, 4 цифры балансового счёта, 16 букв или цифр.
"""

import re

_BY_BBAN = re.compile(r"^[A-Z]{4}\d{4}[A-Z0-9]{16}$")
_LENGTHS = {"BY": 28}


def _to_digits(text: str) -> str:
    return "".join(str(int(ch, 36)) for ch in text)


def _mod97(iban: str) -> int:
    rearranged = iban[4:] + iban[:4]
    return int(_to_digits(rearranged)) % 97


def compact(value: str) -> str:
    return value.replace(" ", "").upper().strip()


def make_iban(country: str, bban: str) -> str:
    """Собрать IBAN с правильными контрольными цифрами."""
    country, bban = country.upper(), compact(bban)
    check = 98 - _mod97(f"{country}00{bban}")
    return f"{country}{check:02d}{bban}"


def validate_iban(value: str, country: str = "BY") -> str | None:
    """None, если IBAN верный; иначе причина по-русски."""
    iban = compact(value)
    if not iban.startswith(country):
        return f"IBAN должен начинаться с {country}"
    length = _LENGTHS.get(country)
    if length and len(iban) != length:
        return f"IBAN {country} должен содержать {length} символов, получено {len(iban)}"
    if not iban[2:4].isdigit() or (country == "BY" and not _BY_BBAN.match(iban[4:])):
        return "неверный формат IBAN"
    if _mod97(iban) != 1:
        return "неверные контрольные цифры IBAN"
    return None


def is_valid_iban(value: str, country: str = "BY") -> bool:
    return validate_iban(value, country) is None


def format_iban(value: str) -> str:
    """Группы по 4 символа: "BY20 DEMO 3012 …"."""
    iban = compact(value)
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))
