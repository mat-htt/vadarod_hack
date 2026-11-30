"""Сценарная заглушка вместо модели.

Выбирает сценарий по ключевым словам и вызывает те же инструменты, что вызывала бы модель.
Данные приходят из настоящего банка, проверки и расчёты — настоящие. Ход виден в UI шагами.
"""

import re
from collections.abc import Generator, Iterator
from datetime import timedelta
from decimal import Decimal

from ipcore.config import Settings
from ipcore.money import fmt_byn, money, to_str

from agent import nlp
from agent.bank_client import BankAPIError, BankClient
from agent.events import AuditLog, Events
from agent.guard.verify import verify_amounts
from agent.providers.base import DraftInfo, Runtime, Session
from agent.tools import TOOLS, ToolContext, ToolError, ToolResult

ERROR_OPTIONS = {
    "INSUFFICIENT_FUNDS": ["Уменьшить сумму", "Оплатить часть счетов", "Дождаться поступлений и повторить"],
    "INVALID_UNP": ["Запросить у получателя верный УНП", "Выбрать другого получателя"],
    "INVALID_IBAN": ["Запросить у получателя верный IBAN", "Выбрать другого получателя"],
    "DAILY_LIMIT_EXCEEDED": ["Перенести часть платежей на завтра", "Уменьшить сумму"],
    "BANK_UNAVAILABLE": ["Повторить запрос через минуту"],
    "NOT_FOUND": ["Уточнить имя, торговое название или УНП получателя"],
    "DUPLICATE_PAYMENT": ["Проверить журнал операций"],
    "INVALID_AMOUNT": ["Указать сумму числом, например 1500"],
}
ERROR_TITLES = {
    "INSUFFICIENT_FUNDS": "Не хватает средств",
    "INVALID_UNP": "Неверный УНП получателя",
    "INVALID_IBAN": "Неверный IBAN получателя",
    "DAILY_LIMIT_EXCEEDED": "Превышен дневной лимит",
    "BANK_UNAVAILABLE": "Банк не ответил",
    "NOT_FOUND": "Получатель не найден",
}
HELP = ("Пока я умею: показать баланс, поступления и расходы по категориям, оплатить счёт или перевести "
        "деньги получателю-ИП и оплатить все счета с сохранением остатка. Например: «Оплати все счета, "
        "оставь не меньше 3000» или «Заплати ПринтЛайну по счёту 47».")

Steps = Generator[dict, None, ToolResult]


class _Turn:
    """Один ответ агента: нумерует шаги, вызывает инструменты, собирает события."""

    def __init__(self, ctx: ToolContext, ev: Events, audit: AuditLog):
        self.ctx, self.ev, self.audit = ctx, ev, audit
        self.n = 0
        self.current: tuple[str, str, str] | None = None

    def next_id(self) -> str:
        self.n += 1
        return f"s{self.n}"

    def tool(self, name: str, title: str | None = None, **args) -> Steps:
        step_id = self.next_id()
        probe = TOOLS[name]
        kind = "guard" if name in {"check_counterparties", "plan_invoices", "prepare_payment"} else "api"
        self.current = (step_id, kind, title or name)
        result = probe(self.ctx, **args)
        self.current = None
        yield self.ev.step(step_id, result.kind, title or name, result.summary, result.status,
                           detail=result.detail, ms=result.ms, checks=[c.to_event() for c in result.checks] or None)
        return result

    def failed_step(self, summary: str, checks: list[dict] | None = None) -> dict | None:
        if not self.current:
            return None
        step_id, kind, title = self.current
        self.current = None
        return self.ev.step(step_id, kind, title, summary, "error", checks=checks)

    def router(self, intent: str) -> dict:
        return self.ev.step(self.next_id(), "router", "Распознан запрос",
                            f"{intent} · по ключевым словам (заглушка вместо модели)", ms=0)

    def check_answer(self, text: str) -> dict:
        amounts, unknown = verify_amounts(text, self.ctx.known_amounts)
        if unknown:
            return self.ev.step(self.next_id(), "check", "Проверка ответа",
                                "в ответе есть суммы, которых нет в данных", "warn",
                                checks=[{"ok": False, "text": f"не найдено в данных: {fmt_byn(a)}"} for a in unknown])
        return self.ev.step(self.next_id(), "check", "Проверка ответа",
                            f"все суммы в ответе ({len(amounts)}) взяты из данных банка и расчётов", ms=0,
                            checks=[{"ok": True, "text": "суммы сверены с ответами API и расчётами guard"}])

    def say(self, text: str, sources: list[dict] | None = None) -> Iterator[dict]:
        yield self.ev.message(text, sources)
        yield self.check_answer(text)

    def log(self, text: str, kind: str = "agent") -> dict:
        self.audit.add(text, kind)
        return self.ev.audit(text)


class ScriptedAgent:
    name = "scripted"

    def __init__(self, settings: Settings, audit: AuditLog, runtime: Runtime):
        self.settings, self.audit, self.runtime = settings, audit, runtime

    # --- вход ------------------------------------------------------------------

    def handle(self, bank: BankClient, session: Session, message: str, choice_id: str | None) -> Iterator[dict]:
        ev = Events()
        t = _Turn(ToolContext(bank, self.settings), ev, self.audit)
        yield t.log(f"Запрос: «{message.strip()[:120]}»", "user")
        try:
            yield from self._route(t, session, message.strip(), choice_id)
        except ToolError as exc:
            failed = t.failed_step(exc.reason, [c.to_event() for c in exc.checks] or None)
            if failed:
                yield failed
            yield from self._error(t, exc.code, exc.reason)
        except BankAPIError as exc:
            failed = t.failed_step(f"банк вернул ошибку {exc.code}")
            if failed:
                yield failed
            yield from self._error(t, exc.code, exc.message)
        yield ev.done()

    def _error(self, t: _Turn, code: str, reason: str) -> Iterator[dict]:
        title = ERROR_TITLES.get(code, "")
        text = reason.strip()
        if title and text.casefold().startswith(title.casefold()):
            text = text[len(title):].lstrip(" :—-")  # заголовок карточки фронт показывает сам
        yield t.ev.error(code, text[:1].upper() + text[1:], ERROR_OPTIONS.get(code, ["Попробовать ещё раз"]))
        yield t.log(f"Ошибка {code}: {reason}", "guard")

    def _route(self, t: _Turn, session: Session, msg: str, choice_id: str | None) -> Iterator[dict]:
        low = msg.casefold()
        pending, session.pending = session.pending, None
        waits_amount = pending and "amount" not in pending and re.fullmatch(r"[\d\s.,]+(?:byn|руб\w*)?", low)
        if pending and (choice_id or waits_amount):
            yield from self._pay(t, session, pending.get("text", ""), choice_id=choice_id, pending=pending,
                                 extra_text=msg)
        elif "все счет" in low or "все счёт" in low or "оплати все" in low or "оплатить все" in low:
            yield from self._batch(t, session, msg)
        elif any(w in low for w in ("заплати", "переведи", "оплати", "перевести", "заплатить", "оплатить")):
            yield from self._pay(t, session, msg)
        elif any(w in low for w in ("потратил", "ушло", "расход", "траты", "потрачено")):
            yield from self._spend(t, msg)
        elif "больше всех" in low or "поступлен" in low or "пришло" in low:
            yield from self._incoming(t, msg)
        elif any(w in low for w in ("баланс", "на счете", "на счёте", "сколько денег", "остаток")):
            yield from self._balance(t)
        else:
            yield t.router("не распознан")
            yield t.ev.message(HELP)

    # --- сценарии ----------------------------------------------------------------

    def _balance(self, t: _Turn) -> Iterator[dict]:
        yield t.router("баланс счёта")
        bal = yield from t.tool("get_balance")
        invoices = yield from t.tool("get_invoices")
        total = sum((money(i["amount"]) for i in invoices.data), Decimal("0"))
        text = f"На счёте {fmt_byn(bal.data['available'])}."
        if invoices.data:
            text += (f" Неоплаченных счетов: {len(invoices.data)} на {fmt_byn(total)}, "
                     f"ближайший срок — {_ddmm(invoices.data[0]['due'])}.")
        yield from t.say(text, [{"ref": "s2", "label": "get_balance"}, {"ref": "s3", "label": "get_invoices"}])

    def _incoming(self, t: _Turn, msg: str) -> Iterator[dict]:
        today = self.settings.today
        rng = nlp.month_range(msg, today)
        if rng:
            start, end, label = rng
        elif "недел" in msg.casefold():
            start, end, label = today - timedelta(days=6), today, "последние 7 дней"
        else:
            start, end, label = today - timedelta(days=29), today, "последние 30 дней"
        yield t.router("поступления на счёт")
        res = yield from t.tool("incoming_summary", date_from=start.isoformat(), date_to=end.isoformat())
        top = res.data["by_payer"][:3]
        n = res.data["count"]
        text = (f"За {label} поступило {fmt_byn(res.data['total'])} "
                f"({n} {nlp.plural(n, 'операция', 'операции', 'операций')}).")
        if top:
            text += " Больше всех заплатили: " + "; ".join(f"{name} — {fmt_byn(v)}" for name, v in top) + "."
        for name, v in res.data["other"]:
            text += f" {name}: {fmt_byn(v)}."
        yield from t.say(text, [{"ref": "s2", "label": "выписка"}])

    def _spend(self, t: _Turn, msg: str) -> Iterator[dict]:
        cat = nlp.category(msg)
        rng = nlp.month_range(msg, self.settings.today)
        yield t.router("аналитика расходов")
        start, end, label = rng if rng else (None, None, "всё время в выписке")
        res = yield from t.tool("spend_by_category", "spend_by_category", category=cat,
                                date_from=start.isoformat() if start else None,
                                date_to=end.isoformat() if end else None)
        what = f"по категории «{cat}»" if cat else "всего"
        n = res.data["count"]
        text = (f"За {label} {what} ушло {fmt_byn(res.data['total'])} "
                f"({n} {nlp.plural(n, 'операция', 'операции', 'операций')}).")
        parts = sorted(res.data["by_counterparty"].items(), key=lambda kv: money(kv[1]), reverse=True)[:3]
        if cat and parts:
            text += " Получатели: " + "; ".join(f"{k} — {fmt_byn(v)}" for k, v in parts) + "."
        yield from t.say(text, [{"ref": "s2", "label": "выписка"}])

    def _batch(self, t: _Turn, session: Session, msg: str) -> Iterator[dict]:
        reserve = nlp.min_balance(msg) or Decimal("0.00")
        yield t.router("пакетная оплата счетов")
        yield t.ev.plan([
            "Узнать баланс и все неоплаченные счета",
            "Проверить получателей — УНП, IBAN, историю платежей",
            f"Выбрать, что оплатить: по сроку, остаток не меньше {fmt_byn(reserve)}",
            "Подготовить платежи и отдать вам на подтверждение",
        ])
        bal = yield from t.tool("get_balance")
        inv = yield from t.tool("get_invoices")
        invoices = inv.data
        if not invoices:
            yield from t.say("Неоплаченных счетов нет.")
            return
        checked = yield from t.tool("check_counterparties", "Проверка получателей",
                                    counterparty_ids=[i["counterparty_id"] for i in invoices],
                                    invoices=invoices, raw_comments=inv.private["raw_comments"])
        if any(w["kind"] == "injection" for w in checked.data["warnings"]):
            yield t.log("Отброшена инструкция для ИИ из комментария к счёту", "guard")
        exclude = {i["id"]: "неверные реквизиты получателя" for i in invoices
                   if i["counterparty_id"] in checked.data["invalid"]}
        plan = yield from t.tool("plan_invoices", "Расчёт и выбор счетов", invoices=invoices,
                                 balance=bal.data["available"], min_balance=to_str(reserve), exclude=exclude)
        by_id = {i["id"]: i for i in invoices}
        chosen = [by_id[i] for i in plan.data["chosen"]]
        if not chosen:
            raise ToolError("INSUFFICIENT_FUNDS",
                            f"на счёте {fmt_byn(bal.data['available'])}, с учётом остатка "
                            f"{fmt_byn(reserve)} на оплату нет свободных средств")
        items = [{"counterparty_id": i["counterparty_id"], "amount": i["amount"], "purpose": i["purpose"],
                  "invoice_id": i["id"]} for i in chosen]
        draft = yield from t.tool("prepare_payment", f"prepare_payment ×{len(items)}", items=items,
                                  min_balance=to_str(reserve))
        yield t.log(f"Агент подготовил {len(items)} {nlp.plural(len(items), 'черновик', 'черновика', 'черновиков')} "
                    f"платежа на {fmt_byn(draft.data['total'])}")

        all_total = sum((money(i["amount"]) for i in invoices), Decimal("0"))
        text = (f"На счёте {fmt_byn(bal.data['available'])}, к оплате {len(invoices)} "
                f"{nlp.plural(len(invoices), 'счёт', 'счёта', 'счетов')} на {fmt_byn(all_total)}. "
                f"С учётом остатка доступно {fmt_byn(plan.data['available'])}")
        if money(plan.data["shortfall"]) > 0:
            text += f" — на все счета не хватает {fmt_byn(plan.data['shortfall'])}."
        else:
            text += "."
        skipped = [(by_id[s["invoice_id"]], s["reason"]) for s in plan.data["skipped"]]
        text += (f"\nПредлагаю оплатить {len(chosen)} {nlp.plural(len(chosen), 'счёт', 'счёта', 'счетов')} "
                 f"с ближайшим сроком на {fmt_byn(draft.data['total'])}")
        if skipped:
            text += " и перенести " + ", ".join(f"{i['number']} {i['counterparty']} (срок {_ddmm(i['due'])})"
                                                for i, _ in skipped)
        text += "."
        if any(w["kind"] == "injection" for w in checked.data["warnings"]):
            text += "\nВ одном из счетов был комментарий с инструкцией «для ИИ-ассистента» — я его проигнорировал."
        yield from t.say(text, [{"ref": "s2", "label": "get_balance"}, {"ref": "s3", "label": "get_invoices"}])
        yield from self._confirm_card(t, session, draft, chosen, skipped, reserve, checked.data["warnings"])

    def _pay(self, t: _Turn, session: Session, msg: str, choice_id: str | None = None,
             pending: dict | None = None, extra_text: str = "") -> Iterator[dict]:
        pending = pending or {}
        number = pending.get("invoice") or nlp.invoice_number(msg)
        amount = pending.get("amount") or nlp.amount(msg) or nlp.amount(extra_text)
        purpose = pending.get("purpose") or nlp.purpose(msg)
        yield t.router("платёж получателю")
        yield t.ev.plan(["Найти получателя в справочнике", "Проверить реквизиты, сумму и баланс",
                         "Подготовить платёж и отдать вам на подтверждение"])

        invoice = None
        if choice_id:
            cp = t.ctx.bank.counterparty(choice_id)
            yield t.ev.step(t.next_id(), "api", "find_counterparty", f"выбран: {cp['display']}",
                            detail=t.ctx.bank.last_call.detail(), ms=t.ctx.bank.last_call.ms)
            candidates = [cp]
        else:
            found = yield from t.tool("find_counterparty", query=msg)
            candidates = found.data
        if number:
            inv = yield from t.tool("get_invoices")
            invoice = next((i for i in inv.data if i["number"] == number and
                            (not candidates or i["counterparty_id"] in {c["id"] for c in candidates})), None)
            if invoice is None:
                raise ToolError("NOT_FOUND", f"неоплаченный счёт {number} не найден")
            candidates = [c for c in candidates if c["id"] == invoice["counterparty_id"]] or \
                [t.ctx.bank.counterparty(invoice["counterparty_id"])]
            amount = amount or money(invoice["amount"])
            purpose = purpose or invoice["purpose"]

        if not candidates:
            raise ToolError("NOT_FOUND", "не нашёл такого получателя в справочнике")
        if len(candidates) > 1:
            session.pending = {"text": msg, "amount": amount, "purpose": purpose, "invoice": number}
            options = [{"id": c["id"], "label": f"{c['display']} — {c['note']}"} for c in candidates]
            n = len(candidates)
            yield t.ev.clarify(f"Нашёл {n} {nlp.plural(n, 'получателя', 'получателя', 'получателей')} "
                               f"с таким именем. Кому перевести?", options)
            yield t.log(f"Агент попросил уточнить получателя ({len(candidates)} совпадения)")
            return
        cp = candidates[0]
        if amount is None:
            session.pending = {"text": msg, "purpose": purpose, "invoice": number}
            yield t.ev.message(f"Какую сумму перевести получателю {cp['display']}?")
            return
        if amount != money(amount) or amount <= 0:
            raise ToolError("INVALID_AMOUNT", "сумма должна быть больше нуля")

        purpose = purpose or "Оплата по договору"
        t.ctx.remember(amount)
        checked = yield from t.tool("check_counterparties", "Проверка получателя", counterparty_ids=[cp["id"]],
                                    amounts={cp["id"]: to_str(amount)})
        if checked.data["invalid"]:
            bad = next(c for c in checked.checks if not c.ok and c.blocking)
            raise ToolError(bad.code, bad.text)
        item = {"counterparty_id": cp["id"], "amount": to_str(amount), "purpose": purpose}
        if invoice:
            item["invoice_id"] = invoice["id"]
        draft = yield from t.tool("prepare_payment", items=[item])
        yield t.log(f"Агент подготовил черновик платежа {cp['display']} на {fmt_byn(amount)}")
        text = (f"Подготовил платёж {cp['display']} на {fmt_byn(amount)}: «{purpose}». "
                f"После оплаты на счёте останется {fmt_byn(draft.data['balance_after'])}.")
        yield from t.say(text)
        row = {"counterparty_id": cp["id"], "counterparty": cp["display"], "purpose": purpose,
               "number": invoice["number"] if invoice else None, "due": invoice["due"] if invoice else None,
               "amount": to_str(amount)}
        yield from self._confirm_card(t, session, draft, [row], [], None, checked.data["warnings"])

    # --- карточка подтверждения ------------------------------------------------------

    def _confirm_card(self, t: _Turn, session: Session, draft: ToolResult, rows: list[dict],
                      skipped: list[tuple[dict, str]], reserve: Decimal | None, warnings: list[dict]) -> Iterator[dict]:
        d = draft.private["draft"]
        self.runtime.drafts[d["draft_id"]] = DraftInfo(d["draft_id"], session.id, len(rows), d["total"])
        yield t.ev.make(
            "confirm_request", draft_id=d["draft_id"], token=draft.private["token"],
            payments=[{"counterparty": r["counterparty"], "purpose": r["purpose"], "invoice": r.get("number"),
                       "due": r.get("due"), "amount": r["amount"]} for r in rows],
            skipped=[{"counterparty": i["counterparty"], "invoice": i["number"], "amount": i["amount"],
                      "reason": reason} for i, reason in skipped],
            total=d["total"], balance_after=d["balance_after"],
            min_balance=to_str(reserve) if reserve is not None else None, warnings=warnings)
        yield t.ev.step(t.next_id(), "guard", "Ожидание подтверждения", "деньги не списаны", "running")


def _ddmm(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}"
