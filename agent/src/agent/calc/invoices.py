"""Подбор счетов к оплате с сохранением минимального остатка."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ipcore.money import money, to_str

REASON_NO_FUNDS = "не хватает средств"


@dataclass(frozen=True)
class Invoice:
    id: str
    number: str
    counterparty_id: str
    counterparty: str
    purpose: str
    amount: Decimal
    due: date


@dataclass(frozen=True)
class Skipped:
    invoice: Invoice
    reason: str


@dataclass
class BatchPlan:
    balance: Decimal
    min_balance: Decimal
    available: Decimal
    chosen: list[Invoice] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    formula: list[str] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return money(sum((i.amount for i in self.chosen), Decimal("0")))

    @property
    def balance_after(self) -> Decimal:
        return self.balance - self.total

    @property
    def shortfall(self) -> Decimal:
        """Сколько не хватает, чтобы оплатить всё."""
        need = sum((i.amount for i in self.chosen), Decimal("0")) + sum(
            (s.invoice.amount for s in self.skipped), Decimal("0"))
        return money(max(need - self.available, Decimal("0")))


def plan_batch(invoices: list[Invoice], balance: Decimal, min_balance: Decimal) -> BatchPlan:
    """Оплатить как можно больше счетов по порядку срока, не опускаясь ниже min_balance.

    Жадно идём по счетам от ближайшего срока; счёт, который уже не помещается, переносим,
    но продолжаем — более поздний и меньший счёт ещё может поместиться.
    """
    balance, min_balance = money(balance), money(min_balance)
    available = money(max(balance - min_balance, Decimal("0")))
    ordered = sorted(invoices, key=lambda i: (i.due, i.number))

    plan = BatchPlan(balance=balance, min_balance=min_balance, available=available)
    plan.formula.append(f"доступно = {to_str(balance)} − {to_str(min_balance)} = {to_str(available)}")
    plan.formula.append("сортировка по сроку: " + ", ".join(i.number for i in ordered))

    left = available
    for inv in ordered:
        if inv.amount <= left:
            plan.chosen.append(inv)
            left -= inv.amount
        else:
            plan.skipped.append(Skipped(inv, REASON_NO_FUNDS))
            plan.formula.append(f"{inv.number} ({to_str(inv.amount)}) > остатка {to_str(left)} → перенос")
    return plan
