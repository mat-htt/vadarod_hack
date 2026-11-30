"""Деньги: только Decimal с двумя знаками. Float не принимаем."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
NBSP = " "
MINUS = "−"


def money(value: Decimal | str | int) -> Decimal:
    """Привести значение к сумме с двумя знаками после запятой."""
    if isinstance(value, float):
        raise TypeError("float для денег запрещён: передайте строку или Decimal")
    try:
        return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"не сумма: {value!r}") from exc


def to_str(value: Decimal | str | int) -> str:
    """Сумма для JSON: строка с двумя знаками, например "2400.00"."""
    return f"{money(value):.2f}"


def fmt_byn(value: Decimal | str | int, currency: bool = True) -> str:
    """Сумма для людей: "18 420,55 BYN" с неразрывными пробелами."""
    amount = money(value)
    sign = MINUS if amount < 0 else ""
    whole, frac = f"{abs(amount):.2f}".split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    text = f"{sign}{NBSP.join(groups)},{frac}"
    return f"{text}{NBSP}BYN" if currency else text
