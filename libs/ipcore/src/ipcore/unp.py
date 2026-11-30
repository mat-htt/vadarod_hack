"""УНП (учётный номер плательщика, Беларусь).

9 знаков: у организаций только цифры, у физлиц первые два знака могут быть буквами.
Контрольный 9-й знак: сумма первых 8 знаков с весами 29, 23, 19, 17, 13, 7, 5, 3 по модулю 11.
Остаток 10 означает, что такой номер не выдаётся.
Алгоритм сверен с python-stdnum (stdnum/by/unp.py).
"""

WEIGHTS = (29, 23, 19, 17, 13, 7, 5, 3)
_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_SECOND_LETTERS = "ABCEHKMOPT"
_FIRST_CHARS = "1234567ABCEHKM"
_CYR_TO_LAT = dict(zip("АВЕКМНОРСТ", "ABEKMHOPCT"))


def normalize(value: str) -> str:
    number = value.replace(" ", "").upper().strip()
    for prefix in ("УНП", "UNP"):
        if number.startswith(prefix):
            number = number[len(prefix):]
    return "".join(_CYR_TO_LAT.get(ch, ch) for ch in number)


def check_digit(first8: str) -> int | None:
    """Контрольная цифра для первых 8 знаков или None, если остаток 10."""
    number = first8
    if not number.isdigit():
        number = number[0] + str(_SECOND_LETTERS.index(number[1])) + number[2:]
    total = sum(w * _ALPHABET.index(ch) for w, ch in zip(WEIGHTS, number))
    digit = total % 11
    return None if digit == 10 else digit


def validate_unp(value: str) -> str | None:
    """None, если УНП верный; иначе причина по-русски."""
    number = normalize(value)
    if len(number) != 9:
        return f"УНП должен состоять из 9 знаков, получено {len(number)}"
    if not number[2:].isdigit():
        return "неверный формат УНП: с 3-го по 9-й знак должны быть цифры"
    head = number[:2]
    if not head.isdigit() and not all(ch in _SECOND_LETTERS for ch in head):
        return "неверный формат УНП: недопустимые буквы"
    if number[0] not in _FIRST_CHARS:
        return "неверный первый знак УНП (код региона)"
    expected = check_digit(number[:8])
    if expected is None or str(expected) != number[8]:
        return "неверная контрольная сумма УНП"
    return None


def is_valid_unp(value: str) -> bool:
    return validate_unp(value) is None


def make_unp(first8: str) -> str | None:
    """Дописать контрольную цифру. None, если для этих 8 цифр номер невозможен."""
    digit = check_digit(first8)
    return None if digit is None else f"{first8}{digit}"
