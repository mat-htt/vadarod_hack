"""Разбор запроса для сценарной заглушки: суммы, номера счетов, месяцы, категории.

Это не «понимание языка», а правила по ключевым словам. Когда подключим модель,
она будет передавать эти значения аргументами инструментов.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from ipcore.money import money

MONTHS = ["январ", "феврал", "март", "апрел", "ма", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр"]
MONTH_NAMES = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь",
               "ноябрь", "декабрь"]
CATEGORIES = {
    "реклам": "Реклама", "аренд": "Аренда", "доставк": "Доставка", "хостинг": "Хостинг и IT",
    "печат": "Полиграфия", "полиграф": "Полиграфия", "ремонт": "Ремонт", "комисси": "Комиссии банка",
    "дизайн": "Дизайн",
}
_NUM = r"\d[\d  ]*(?:[.,]\d{1,2})?"
_INVOICE = re.compile(r"(?:№\s*|сч[её]т[ауе]?\s*(?:№\s*)?)(\d+)", re.IGNORECASE)
_MIN_BALANCE = re.compile(
    r"(?:оставь|оставить|осталось|остаток|не\s+меньше|не\s+менее|минимум|≥|>=)\D{0,25}?(" + _NUM + ")",
    re.IGNORECASE)


def _to_decimal(raw: str) -> Decimal:
    return money(re.sub(r"[  ]", "", raw).replace(",", "."))


def invoice_number(text: str) -> str | None:
    m = _INVOICE.search(text)
    return f"№{m.group(1)}" if m else None


def min_balance(text: str) -> Decimal | None:
    m = _MIN_BALANCE.search(text)
    return _to_decimal(m.group(1)) if m else None


def amount(text: str) -> Decimal | None:
    """Первая сумма в тексте, не считая номера счёта и минимального остатка."""
    cleaned = _INVOICE.sub(" ", text)
    cleaned = _MIN_BALANCE.sub(" ", cleaned)
    m = re.search(r"(?<![\w№])(" + _NUM + r")(?:\s*(?:byn|руб|р\.|бел))?", cleaned, re.IGNORECASE)
    if not m:
        return None
    value = _to_decimal(m.group(1).strip())
    return value if value > 0 else None


def purpose(text: str) -> str | None:
    m = re.search(r"\bза\s+(.+)$", text.strip(), re.IGNORECASE)
    if not m:
        return None
    tail = m.group(1).strip(" .!")
    if not tail:
        return None
    first, _, rest = tail.partition(" ")
    # «за доставку» → «Доставка», «за аренду офиса» → «Аренда офиса»: грубо, но для назначения хватает
    if len(first) > 3 and first[-1] in "ую" and first[-2] not in "уюаоеиы":
        first = first[:-1] + ("а" if first[-1] == "у" else "я")
    tail = f"{first} {rest}".strip()
    return tail[:1].upper() + tail[1:]


def month_range(text: str, today: date) -> tuple[date, date, str] | None:
    lower = text.casefold()
    for i, stem in enumerate(MONTHS):
        pattern = r"\bма[йяе]\b" if stem == "ма" else r"\b" + stem
        if re.search(pattern, lower):
            month = i + 1
            year = today.year if month <= today.month else today.year - 1
            start = date(year, month, 1)
            end = (date(year + (month == 12), month % 12 + 1, 1)) - timedelta(days=1)
            return start, min(end, today), f"{MONTH_NAMES[i]} {year}"
    return None


def category(text: str) -> str | None:
    lower = text.casefold()
    return next((cat for stem, cat in CATEGORIES.items() if stem in lower), None)


def plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many
