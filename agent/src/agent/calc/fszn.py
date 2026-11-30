"""Взносы ИП в ФСЗН «за себя».

Правило по сообщению Минтруда (pravo.by, 06.11.2026): 35 % от фактического дохода, но не более
35 % от суммы 12 МЗП за год; при неполном годе — не более суммы МЗП за месяцы работы.
Срок — не позднее 31 марта следующего года. Ставка, МЗП и срок — в config/app.toml [fszn].
Льготы и НПД здесь не учитываются: расчёт демонстрационный.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from ipcore.money import money, to_str


@dataclass
class FsznCalc:
    income: Decimal
    cap_base: Decimal        # сумма МЗП за месяцы работы — верхний предел базы
    base: Decimal            # с чего считаем 35 %
    rate: Decimal
    contribution: Decimal
    capped: bool
    formula: list[str] = field(default_factory=list)


def calc_fszn(income: Decimal, mzp: Decimal, rate: Decimal, months: int = 12) -> FsznCalc:
    if not 1 <= months <= 12:
        raise ValueError("месяцев работы должно быть от 1 до 12")
    income, mzp = money(income), money(mzp)
    cap_base = money(mzp * months)
    capped = income > cap_base
    base = cap_base if capped else max(income, Decimal("0.00"))
    contribution = money(base * rate)
    pct = f"{rate * 100:.0f}%"
    formula = [
        f"доход по выписке = {to_str(income)}",
        f"предел базы = {months} × МЗП {to_str(mzp)} = {to_str(cap_base)}",
        f"база = {'предел (доход выше)' if capped else 'фактический доход'} = {to_str(base)}",
        f"взносы = {pct} × {to_str(base)} = {to_str(contribution)}",
    ]
    return FsznCalc(income, cap_base, base, rate, contribution, capped, formula)
