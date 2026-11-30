"""Детерминированные проверки перед подготовкой платежа.

Это граница безопасности: модель может предложить что угодно, но черновик платежа
создаётся только если здесь нет блокирующих ошибок.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from ipcore.iban import validate_iban
from ipcore.money import fmt_byn, money
from ipcore.unp import validate_unp


@dataclass(frozen=True)
class Check:
    ok: bool
    text: str
    code: str | None = None
    blocking: bool = True  # False — предупреждение, платёж не останавливает

    def to_event(self) -> dict:
        """Формат элемента checks в событии step (см. contracts/events.md)."""
        return {"ok": self.ok, "text": self.text}


@dataclass
class GuardResult:
    checks: list[Check] = field(default_factory=list)

    @property
    def errors(self) -> list[Check]:
        return [c for c in self.checks if not c.ok and c.blocking]

    @property
    def warnings(self) -> list[Check]:
        return [c for c in self.checks if not c.ok and not c.blocking]

    @property
    def passed(self) -> bool:
        return not self.errors

    def to_events(self) -> list[dict]:
        return [c.to_event() for c in self.checks]


def check_counterparty(name: str, unp: str, iban: str) -> list[Check]:
    checks = []
    unp_error = validate_unp(unp)
    if unp_error:
        checks.append(Check(False, f"{name}: {unp_error} ({unp})", "INVALID_UNP"))
    else:
        checks.append(Check(True, f"{name}: УНП {unp} верный"))
    iban_error = validate_iban(iban)
    if iban_error:
        checks.append(Check(False, f"{name}: {iban_error}", "INVALID_IBAN"))
    else:
        checks.append(Check(True, f"{name}: IBAN верный"))
    return checks


def check_funds(
    balance: Decimal,
    total: Decimal,
    min_balance: Decimal,
    daily_spent: Decimal,
    daily_limit: Decimal,
) -> list[Check]:
    balance, total, min_balance = money(balance), money(total), money(min_balance)
    daily_spent, daily_limit = money(daily_spent), money(daily_limit)

    if total <= 0:
        return [Check(False, "сумма платежа должна быть больше нуля", "INVALID_AMOUNT")]

    checks = []
    after = balance - total
    if after < 0:
        checks.append(Check(
            False, f"не хватает средств: нужно {fmt_byn(total)}, на счёте {fmt_byn(balance)}, "
                   f"не хватает {fmt_byn(-after)}", "INSUFFICIENT_FUNDS"))
    elif after < min_balance:
        checks.append(Check(
            False, f"после платежа останется {fmt_byn(after)} — меньше заданного минимума "
                   f"{fmt_byn(min_balance)}", "INSUFFICIENT_FUNDS"))
    else:
        checks.append(Check(True, f"баланс достаточен, останется {fmt_byn(after)}"))

    if daily_spent + total > daily_limit:
        left = max(daily_limit - daily_spent, Decimal("0"))
        checks.append(Check(
            False, f"превышен дневной лимит {fmt_byn(daily_limit)}: сегодня можно ещё {fmt_byn(left)}",
            "DAILY_LIMIT_EXCEEDED"))
    else:
        checks.append(Check(True, f"дневной лимит {fmt_byn(daily_limit)} не превышен"))
    return checks


def check_payment(
    counterparties: list[tuple[str, str, str]],
    balance: Decimal,
    total: Decimal,
    min_balance: Decimal,
    daily_spent: Decimal,
    daily_limit: Decimal,
    warnings: list[str] | None = None,
) -> GuardResult:
    """Все проверки для черновика: контрагенты (имя, УНП, IBAN), средства, лимиты, предупреждения."""
    result = GuardResult()
    for name, unp, iban in counterparties:
        result.checks.extend(check_counterparty(name, unp, iban))
    result.checks.extend(check_funds(balance, total, min_balance, daily_spent, daily_limit))
    for text in warnings or []:
        result.checks.append(Check(False, text, "WARNING", blocking=False))
    return result
