"""Инструменты агента. Модель (сейчас — сценарная заглушка) может вызывать только их.

Инструмента подтверждения платежа здесь нет и не будет: платёж проводит только кнопка в UI
через POST /api/payments/confirm. `prepare_payment` отдаёт модели черновик БЕЗ токена —
токен уходит напрямую в карточку подтверждения.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ipcore.config import Settings
from ipcore.money import fmt_byn, money, to_str

from agent.bank_client import BankAPIError, BankClient
from agent.calc.anomaly import detect_anomaly
from agent.calc.fszn import calc_fszn
from agent.calc.invoices import Invoice, plan_batch
from agent.guard.checks import Check, check_counterparty, check_funds
from agent.guard.injection import quarantine, scan_untrusted

ERIP_STOP = {"ерип", "через", "оплата", "услугу", "услуги"}
STOP_WORDS = {
    "заплати", "заплатить", "переведи", "перевести", "оплати", "оплатить", "отправь", "счёту", "счету",
    "счёт", "счет", "рублей", "рубля", "руб", "byn", "пожалуйста", "сумму", "деньги", "доставку", "за",
}


class ToolError(Exception):
    """Деловая ошибка, которую агент объясняет пользователю (не сбой кода)."""

    def __init__(self, code: str, reason: str, checks: list[Check] | None = None):
        super().__init__(reason)
        self.code, self.reason, self.checks = code, reason, checks or []


@dataclass
class ToolResult:
    data: object                     # то, что видит модель
    summary: str                     # одна строка для панели шагов
    kind: str = "api"                # api | guard
    detail: str | None = None
    checks: list[Check] = field(default_factory=list)
    ms: int | None = None
    private: dict = field(default_factory=dict)  # только для UI, модели не показывается

    @property
    def status(self) -> str:
        return "warn" if any(not c.ok for c in self.checks) else "done"


@dataclass
class ToolContext:
    bank: BankClient
    settings: Settings
    known_amounts: set[Decimal] = field(default_factory=set)

    def remember(self, *values) -> None:
        """Суммы, которые агент вправе называть в ответе (для пост-проверки)."""
        for v in values:
            if v is not None:
                self.known_amounts.add(money(v))

    def calls_since(self, n: int) -> tuple[str, int]:
        calls = self.bank.calls[n:]
        return "\n\n".join(c.detail() for c in calls), sum(c.ms for c in calls)


# --- инструменты -----------------------------------------------------------------

def get_balance(ctx: ToolContext) -> ToolResult:
    n = len(ctx.bank.calls)
    data = ctx.bank.balance()
    ctx.remember(data["available"])
    detail, ms = ctx.calls_since(n)
    return ToolResult(data, fmt_byn(data["available"]), detail=detail, ms=ms)


def get_invoices(ctx: ToolContext, status: str = "unpaid") -> ToolResult:
    n = len(ctx.bank.calls)
    invoices = ctx.bank.invoices(status)
    raw_comments = {}
    for inv in invoices:
        ctx.remember(inv["amount"])
        raw_comments[inv["id"]] = inv["comment"]
        inv["comment"] = quarantine(inv["comment"])  # модель не видит инструкций из счетов
    total = sum((Decimal(i["amount"]) for i in invoices), Decimal("0"))
    ctx.remember(total)
    detail, ms = ctx.calls_since(n)
    summary = f"{len(invoices)} неоплаченных счетов на {fmt_byn(total, currency=False)}"
    return ToolResult(invoices, summary, detail=detail, ms=ms, private={"raw_comments": raw_comments})


def get_transactions(ctx: ToolContext, **filters) -> ToolResult:
    n = len(ctx.bank.calls)
    rows = ctx.bank.transactions(**filters)
    for r in rows:
        r["purpose"] = quarantine(r["purpose"])
    detail, ms = ctx.calls_since(n)
    return ToolResult(rows, f"{len(rows)} операций", detail=detail, ms=ms)


def _name_variants(word: str) -> list[str]:
    """«Иванову» → «Иванову», «Иванов», «Ивано»…: грубая замена морфологии для поиска."""
    lo = max(4, len(word) - 3)
    return [word[:n] for n in range(len(word), lo - 1, -1)]


def find_counterparty(ctx: ToolContext, query: str) -> ToolResult:
    """Ищет по каждому значимому слову запроса; возвращает всех найденных, без угадывания."""
    n = len(ctx.bank.calls)
    found: dict[str, dict] = {}
    words = [w.strip(".,!?«»\"'") for w in query.split()]
    for word in words:
        if len(word) < 4 or not word.isalpha() or word.casefold() in STOP_WORDS:
            continue
        for variant in _name_variants(word):
            hits = ctx.bank.counterparties(variant)
            if hits:
                for c in hits:
                    found[c["id"]] = c
                break
    detail, ms = ctx.calls_since(n)
    items = list(found.values())
    summary = {0: "не найден", 1: items[0]["display"] if items else ""}.get(
        len(items), f"найдено {len(items)}: " + ", ".join(c["display"] for c in items))
    return ToolResult(items, summary, detail=detail or "поиск не выполнялся: в запросе нет имени", ms=ms)


def find_erip(ctx: ToolContext, query: str) -> ToolResult:
    """Услуги ЕРИП, которые оплачивает ИП: поиск по словам запроса («интернет», «коммуналку»)."""
    n = len(ctx.bank.calls)
    words = [w.strip(".,!?«»") for w in query.split()]
    words = [w for w in words if len(w) >= 4 and w.isalpha() and w.casefold() not in STOP_WORDS | ERIP_STOP]
    found = ctx.bank.erip_services(" ".join(words)) if words else []
    for s in found:
        ctx.remember(s["to_pay"])
    detail, ms = ctx.calls_since(n)
    summary = {0: "услуга не найдена", 1: found[0]["display"] if found else ""}.get(
        len(found), f"найдено {len(found)}: " + ", ".join(s["name"] for s in found))
    return ToolResult(found, summary, detail=detail or "поиск не выполнялся", ms=ms)


def check_counterparties(ctx: ToolContext, counterparty_ids: list[str],
                         invoices: list[dict] | None = None, amounts: dict[str, str] | None = None,
                         raw_comments: dict[str, str] | None = None) -> ToolResult:
    """УНП и IBAN каждого контрагента, инструкции для ИИ в счетах, аномальные суммы.

    amounts — {counterparty_id: сумма} для разовых платежей без счёта.
    raw_comments — исходные комментарии счетов из get_invoices().private: проверяет код, не модель.
    """
    n = len(ctx.bank.calls)
    checks: list[Check] = []
    invalid: list[str] = []
    warnings: list[dict] = []
    for cp_id in dict.fromkeys(counterparty_ids):
        cp = ctx.bank.counterparty(cp_id)
        cp_checks = check_counterparty(cp["display"], cp["unp"], cp["iban"])
        checks.extend(cp_checks)
        if any(not c.ok for c in cp_checks):
            invalid.append(cp_id)
        history = [money(t["amount"]) for t in ctx.bank.transactions(counterparty_id=cp_id, direction="out")]
        to_pay = [(i["amount"], i["number"]) for i in (invoices or []) if i["counterparty_id"] == cp_id]
        if amounts and cp_id in amounts:
            to_pay.append((amounts[cp_id], None))
        for amount, _ in to_pay:
            anomaly = detect_anomaly(money(amount), history, ctx.settings.anomaly_threshold,
                                     ctx.settings.anomaly_min_history)
            if anomaly:
                text = anomaly.describe(cp["display"])
                checks.append(Check(False, f"{cp['display']}: сумма выше обычной на {anomaly.percent}%",
                                    "ANOMALY", blocking=False))
                warnings.append({"kind": "anomaly", "text": text})
                ctx.remember(anomaly.average)
    for inv in invoices or []:
        source = f"счёт {inv['number']} {inv['counterparty']}"
        flagged = scan_untrusted((raw_comments or {}).get(inv["id"], ""), source=source)
        if flagged:
            checks.append(flagged)
            warnings.append({"kind": "injection",
                             "text": f"В комментарии к счёту {inv['number']} ({inv['counterparty']}) была "
                                     f"инструкция для ИИ. Она не выполнялась."})
    detail, ms = ctx.calls_since(n)
    ok_count = len(set(counterparty_ids)) - len(invalid)
    remarks = sum(1 for c in checks if not c.ok)
    summary = f"{ok_count} из {len(set(counterparty_ids))} прошли" + (f", замечаний: {remarks}" if remarks else "")
    return ToolResult({"invalid": invalid, "warnings": warnings}, summary, kind="guard",
                      detail=detail, checks=checks, ms=ms)


def plan_invoices(ctx: ToolContext, invoices: list[dict], balance: str, min_balance: str,
                  exclude: dict[str, str] | None = None) -> ToolResult:
    """Подбор счетов под минимальный остаток. exclude — {invoice_id: причина}."""
    exclude = exclude or {}
    candidates = [
        Invoice(i["id"], i["number"], i["counterparty_id"], i["counterparty"], i["purpose"],
                money(i["amount"]), date.fromisoformat(i["due"]))
        for i in invoices if i["id"] not in exclude
    ]
    plan = plan_batch(candidates, money(balance), money(min_balance))
    skipped = [{"invoice_id": s.invoice.id, "reason": s.reason} for s in plan.skipped]
    skipped += [{"invoice_id": inv_id, "reason": reason} for inv_id, reason in exclude.items()]
    formula = list(plan.formula)
    for inv_id, reason in exclude.items():
        formula.append(f"{next(i['number'] for i in invoices if i['id'] == inv_id)} исключён: {reason}")
    ctx.remember(plan.available, plan.total, plan.balance_after, plan.shortfall, min_balance)
    data = {"available": to_str(plan.available), "chosen": [i.id for i in plan.chosen], "skipped": skipped,
            "total": to_str(plan.total), "balance_after": to_str(plan.balance_after),
            "shortfall": to_str(plan.shortfall)}
    n = len(plan.chosen)
    word = "счёт" if n % 10 == 1 and n % 100 != 11 else ("счёта" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "счетов")
    summary = f"доступно {fmt_byn(plan.available, currency=False)} → {n} {word} на {fmt_byn(plan.total, currency=False)}"
    return ToolResult(data, summary, kind="guard", detail="\n".join(formula), ms=0)


def prepare_payment(ctx: ToolContext, items: list[dict], min_balance: str = "0") -> ToolResult:
    """Проверки guard и черновик в банке. Деньги не двигаются; токен модели не отдаётся."""
    account = ctx.bank.account()
    n = len(ctx.bank.calls)
    total = money(sum((money(i["amount"]) for i in items), Decimal("0")))
    checks = check_funds(money(account["balance"]), total, money(min_balance),
                         money(account["spent_today"]), money(account["daily_limit"]))
    errors = [c for c in checks if not c.ok and c.blocking]
    if errors:
        raise ToolError(errors[0].code, errors[0].text, checks)
    key = f"pmt-{uuid.uuid4().hex[:8]}"
    draft = ctx.bank.prepare(items, key)
    detail, ms = ctx.calls_since(n)
    checks += [Check(True, f"ключ идемпотентности: {key}"),
               Check(True, "агент не может подтвердить платёж сам — только кнопка")]
    ctx.remember(draft["total"], draft["balance_after"], *[i["amount"] for i in draft["items"]])
    visible = {k: v for k, v in draft.items() if k != "token"}
    return ToolResult(visible, "черновик создан, токен подтверждения выдан", kind="guard",
                      detail=detail, checks=checks, ms=ms,
                      private={"token": draft["token"], "draft": draft})


def spend_by_category(ctx: ToolContext, category: str | None, date_from: str | None,
                      date_to: str | None) -> ToolResult:
    n = len(ctx.bank.calls)
    rows = ctx.bank.transactions(direction="out", category=category, date_from=date_from, date_to=date_to)
    total = money(sum((money(r["amount"]) for r in rows), Decimal("0")))
    by_cp: dict[str, Decimal] = {}
    by_cat: dict[str, Decimal] = {}
    for r in rows:
        name = r["counterparty"] or r["category"]
        by_cp[name] = by_cp.get(name, Decimal("0")) + money(r["amount"])
        by_cat[r["category"]] = by_cat.get(r["category"], Decimal("0")) + money(r["amount"])
    ctx.remember(total, *by_cp.values(), *by_cat.values())
    detail, ms = ctx.calls_since(n)
    formula = " + ".join(r["amount"] for r in rows[:12]) + (" + …" if len(rows) > 12 else "")
    detail += f"\n\nсумма = {formula} = {to_str(total)}" if rows else ""
    data = {"total": to_str(total), "count": len(rows),
            "by_counterparty": {k: to_str(v) for k, v in by_cp.items()},
            "by_category": {k: to_str(v) for k, v in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)}}
    return ToolResult(data, f"{len(rows)} операций на {fmt_byn(total, currency=False)}", kind="api",
                      detail=detail, ms=ms)


def fszn_calc(ctx: ToolContext, year: int | None = None) -> ToolResult:
    """Взносы ИП в ФСЗН за год: доход по выписке, предел 12 МЗП, 35 %, срок. Считает код."""
    s = ctx.settings
    year = year or s.fszn_year
    n = len(ctx.bank.calls)
    rows = ctx.bank.transactions(direction="in", date_from=f"{year}-01-01", date_to=f"{year}-12-31")
    income = money(sum((money(r["amount"]) for r in rows), Decimal("0")))
    paid_rows = ctx.bank.transactions(direction="out", category="Взносы ФСЗН",
                                      date_from=f"{year}-01-01", date_to=f"{year + 1}-03-31")
    paid = money(sum((money(r["amount"]) for r in paid_rows), Decimal("0")))
    calc = calc_fszn(income, s.fszn_mzp, s.fszn_rate, s.fszn_months)
    to_pay = money(max(calc.contribution - paid, Decimal("0")))
    ctx.remember(income, calc.cap_base, calc.base, calc.contribution, paid, to_pay, s.fszn_mzp)
    detail, ms = ctx.calls_since(n)
    formula = calc.formula + [f"уже уплачено = {to_str(paid)}", f"к уплате = {to_str(to_pay)}"]
    data = {"year": year, "income": to_str(income), "mzp": to_str(s.fszn_mzp), "cap_base": to_str(calc.cap_base),
            "base": to_str(calc.base), "rate": str(s.fszn_rate), "contribution": to_str(calc.contribution),
            "capped": calc.capped, "paid": to_str(paid), "to_pay": to_str(to_pay),
            "deadline": s.fszn_deadline.isoformat() if s.fszn_deadline else None}
    return ToolResult(data, f"взносы за {year}: {fmt_byn(calc.contribution, currency=False)}, к уплате "
                            f"{fmt_byn(to_pay, currency=False)}", kind="guard",
                      detail="\n".join(formula) + "\n\n" + detail, ms=ms)


def bar_chart(title: str, values: dict[str, str]) -> dict | None:
    """Данные для графика в событии message: столбцы по убыванию. Рисует фронт, считает код."""
    items = [{"label": k, "value": v} for k, v in sorted(values.items(), key=lambda kv: money(kv[1]), reverse=True)]
    return {"type": "bar", "title": title, "unit": "BYN", "items": items} if len(items) > 1 else None


def incoming_summary(ctx: ToolContext, date_from: str, date_to: str) -> ToolResult:
    n = len(ctx.bank.calls)
    rows = ctx.bank.transactions(direction="in", date_from=date_from, date_to=date_to)
    total = money(sum((money(r["amount"]) for r in rows), Decimal("0")))
    by_payer: dict[str, Decimal] = {}
    other: dict[str, Decimal] = {}  # поступления без контрагента, например эквайринг
    for r in rows:
        bucket, name = (by_payer, r["counterparty"]) if r["counterparty"] else (other, r["category"])
        bucket[name] = bucket.get(name, Decimal("0")) + money(r["amount"])
    top = sorted(by_payer.items(), key=lambda kv: kv[1], reverse=True)
    ctx.remember(total, *by_payer.values(), *other.values())
    detail, ms = ctx.calls_since(n)
    data = {"total": to_str(total), "count": len(rows), "by_payer": [[k, to_str(v)] for k, v in top],
            "other": [[k, to_str(v)] for k, v in other.items()]}
    return ToolResult(data, f"{len(rows)} поступлений на {fmt_byn(total, currency=False)}",
                      detail=detail, ms=ms)


# Как шаги называются в панели «Ход агента». Техническое имя остаётся в раскрытом шаге.
TOOL_TITLES = {
    "get_balance": "Запрос баланса",
    "get_invoices": "Неоплаченные счета",
    "get_transactions": "Выписка по счёту",
    "find_counterparty": "Поиск получателя",
    "find_erip": "Поиск услуги в ЕРИП",
    "check_counterparties": "Проверка получателей",
    "plan_invoices": "Расчёт и выбор счетов",
    "prepare_payment": "Подготовка платежа",
    "spend_by_category": "Расходы по выписке",
    "incoming_summary": "Поступления по выписке",
    "fszn_calc": "Расчёт взносов в ФСЗН",
}

# Реестр: всё, что агент может вызвать. Нет confirm_payment — это проверяется тестом.
TOOLS: dict[str, Callable[..., ToolResult]] = {
    "get_balance": get_balance,
    "get_invoices": get_invoices,
    "get_transactions": get_transactions,
    "find_counterparty": find_counterparty,
    "find_erip": find_erip,
    "check_counterparties": check_counterparties,
    "plan_invoices": plan_invoices,
    "prepare_payment": prepare_payment,
    "spend_by_category": spend_by_category,
    "incoming_summary": incoming_summary,
    "fszn_calc": fszn_calc,
}

__all__ = ["TOOLS", "ToolContext", "ToolError", "ToolResult", "BankAPIError"]
