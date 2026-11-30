"""Аномалия суммы: платёж заметно выше обычного для этого контрагента."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from ipcore.money import fmt_byn, money


@dataclass(frozen=True)
class Anomaly:
    amount: Decimal
    average: Decimal
    deviation: Decimal  # доля: 0.38 значит +38%

    @property
    def percent(self) -> int:
        return int((self.deviation * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def describe(self, counterparty: str) -> str:
        return (f"{counterparty}: сумма на {self.percent}% выше обычной для этого контрагента "
                f"(средняя {fmt_byn(self.average, currency=False)}). Проверьте счёт.")


def detect_anomaly(
    amount: Decimal,
    history: list[Decimal],
    threshold: Decimal,
    min_history: int,
) -> Anomaly | None:
    """Anomaly, если сумма выше средней прошлых платежей больше чем на threshold."""
    if len(history) < min_history:
        return None
    average = money(sum(history, Decimal("0")) / len(history))
    if average <= 0:
        return None
    deviation = (money(amount) - average) / average
    return Anomaly(money(amount), average, deviation) if deviation > threshold else None
