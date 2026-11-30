"""Пост-проверка ответа: каждая сумма в тексте должна быть взята из данных банка или расчётов кода.

Детерминированная замена проверки моделью: ловит выдуманные цифры.
"""

import re
from decimal import Decimal

from ipcore.money import money

_AMOUNT = re.compile(r"(?<![\d,])(\d{1,3}(?:[   ]\d{3})*|\d+),(\d{2})(?!\d)")


def amounts_in_text(text: str) -> list[Decimal]:
    found = []
    for whole, frac in _AMOUNT.findall(text):
        digits = re.sub(r"\D", "", whole)
        found.append(money(f"{digits}.{frac}"))
    return found


def verify_amounts(text: str, known: set[Decimal]) -> tuple[list[Decimal], list[Decimal]]:
    """(найденные суммы, суммы, которых нет среди известных)."""
    amounts = amounts_in_text(text)
    known = {money(k) for k in known}
    return amounts, [a for a in amounts if a not in known]
