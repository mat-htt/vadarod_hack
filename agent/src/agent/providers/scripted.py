"""Сценарная заглушка вместо модели.

Выбирает сценарий по ключевым словам и вызывает те же инструменты, что вызывала бы модель.
Данные приходят из настоящего банка, проверки и расчёты — настоящие. Ход виден в UI шагами.
"""

import re
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal

from ipcore.config import Settings
from ipcore.money import fmt_byn, money, to_str

from agent import nlp
from agent.bank_client import BankClient
from agent.events import AuditLog, Events
from agent.providers.base import Runtime, Session
from agent.providers.turn import Turn, confirm_card
from agent.tools import ToolContext, ToolError, bar_chart

PAY_WORDS = ("заплати", "оплати", "оплатить", "заплатить", "переведи")
ERIP_WORDS = ("интернет", "связь", "телефон", "мобильн", "коммунал", "жкх", "электро", "свет")

HELP = ("Пока я умею: показать баланс, поступления и расходы по категориям, оплатить счёт или перевести "
        "деньги получателю-ИП, оплатить услуги через ЕРИП и оплатить все счета с сохранением остатка. Например: «Оплати все счета, "
        "оставь не меньше 3000» или «Заплати ПринтЛайну по счёту 47».")

class ScriptedAgent:
    name = "scripted"

    def __init__(self, settings: Settings, audit: AuditLog, runtime: Runtime):
        self.settings, self.audit, self.runtime = settings, audit, runtime

    # --- вход ------------------------------------------------------------------

    def handle(self, bank: BankClient, session: Session, message: str, choice_id: str | None) -> Iterator[dict]:
        t = Turn(ToolContext(bank, self.settings), Events(), self.audit)
        yield t.log(f"Запрос: «{message.strip()[:120]}»", "user")
        yield from t.run(lambda: self._route(t, session, message.strip(), choice_id))

    def _route(self, t: Turn, session: Session, msg: str, choice_id: str | None) -> Iterator[dict]:
        low = msg.casefold()
        pending, session.pending = session.pending, None
        waits_amount = pending and "amount" not in pending and re.fullmatch(r"[\d\s.,]+(?:byn|руб\w*)?", low)
        if pending and (choice_id or waits_amount) and pending.get("intent") == "erip":
            yield from self._erip(t, session, pending.get("text", ""), choice_id=choice_id)
        elif pending and (choice_id or waits_amount):
            yield from self._pay(t, session, pending.get("text", ""), choice_id=choice_id, pending=pending,
                                 extra_text=msg)
        elif "фсзн" in low or "взнос" in low:
            yield from self._fszn(t, session, msg)
        elif "ерип" in low or (any(w in low for w in PAY_WORDS) and any(w in low for w in ERIP_WORDS)):
            yield from self._erip(t, session, msg)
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

    def _balance(self, t: Turn) -> Iterator[dict]:
        yield t.router("баланс счёта")
        bal = yield from t.tool("get_balance")
        invoices = yield from t.tool("get_invoices")
        total = sum((money(i["amount"]) for i in invoices.data), Decimal("0"))
        text = f"На счёте {fmt_byn(bal.data['available'])}."
        if invoices.data:
            text += (f" Неоплаченных счетов: {len(invoices.data)} на {fmt_byn(total)}, "
                     f"ближайший срок — {_ddmm(invoices.data[0]['due'])}.")
        yield from t.say(text, [{"ref": "s2", "label": "баланс"}, {"ref": "s3", "label": "счета к оплате"}])

    def _incoming(self, t: Turn, msg: str) -> Iterator[dict]:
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

    def _spend(self, t: Turn, msg: str) -> Iterator[dict]:
        cat = nlp.category(msg)
        rng = nlp.month_range(msg, self.settings.today)
        yield t.router("аналитика расходов")
        start, end, label = rng if rng else (None, None, "всё время в выписке")
        res = yield from t.tool("spend_by_category", category=cat,
                                date_from=start.isoformat() if start else None,
                                date_to=end.isoformat() if end else None)
        what = f"по категории «{cat}»" if cat else "всего"
        n = res.data["count"]
        text = (f"За {label} {what} ушло {fmt_byn(res.data['total'])} "
                f"({n} {nlp.plural(n, 'операция', 'операции', 'операций')}).")
        parts = sorted(res.data["by_counterparty"].items(), key=lambda kv: money(kv[1]), reverse=True)[:3]
        chart = None
        if cat and parts:
            text += " Получатели: " + "; ".join(f"{k} — {fmt_byn(v)}" for k, v in parts) + "."
        elif not cat:
            top = list(res.data["by_category"].items())[:3]
            if top:
                text += " Больше всего: " + "; ".join(f"{k} — {fmt_byn(v)}" for k, v in top) + "."
            chart = bar_chart(f"Расходы по категориям, {label}", res.data["by_category"])
        yield from t.say(text, [{"ref": "s2", "label": "выписка"}], chart)

    def _batch(self, t: Turn, session: Session, msg: str) -> Iterator[dict]:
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
        n_items = len(items)
        draft = yield from t.tool("prepare_payment", f"Подготовка {n_items} "
                                  f"{nlp.plural(n_items, 'платежа', 'платежей', 'платежей')}", items=items,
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
        yield from t.say(text, [{"ref": "s2", "label": "баланс"}, {"ref": "s3", "label": "счета к оплате"}])
        yield from confirm_card(self.runtime, t, session, draft, chosen, skipped, reserve, checked.data["warnings"])

    def _fszn(self, t: Turn, session: Session, msg: str) -> Iterator[dict]:
        yield t.router("взносы в ФСЗН")
        yield t.ev.plan(["Посчитать доход за год по выписке", "Применить ставку 35 % и предел 12 МЗП",
                         "Подготовить платёж через ЕРИП и отдать вам на подтверждение"])
        res = yield from t.tool("fszn_calc")
        d = res.data
        deadline = f"{d['deadline'][8:10]}.{d['deadline'][5:7]}.{d['deadline'][:4]}" if d["deadline"] else "—"
        if d["capped"]:
            why = (f"Доход за {d['year']} год по выписке — {fmt_byn(d['income'])}, это больше 12 МЗП "
                   f"({fmt_byn(d['cap_base'])}), поэтому взносы считаются от предела: "
                   f"35 % × {fmt_byn(d['cap_base'])} = {fmt_byn(d['contribution'])}.")
        else:
            why = (f"Доход за {d['year']} год по выписке — {fmt_byn(d['income'])}, это меньше 12 МЗП, "
                   f"поэтому взносы — 35 % от дохода: {fmt_byn(d['contribution'])}.")
        if money(d["to_pay"]) <= 0:
            yield from t.say(f"{why} Взносы за {d['year']} год уже уплачены.")
            return
        svc = t.ctx.bank.erip_service("er_05")
        draft = yield from t.tool("prepare_payment", items=[
            {"erip_service_id": svc["id"], "amount": d["to_pay"], "purpose": f"Взносы ИП в ФСЗН за {d['year']} год"}])
        yield t.log(f"Агент подготовил платёж в ФСЗН на {fmt_byn(d['to_pay'])}")
        yield from t.say(f"{why} Срок уплаты — до {deadline}. Подготовил платёж через ЕРИП на "
                         f"{fmt_byn(d['to_pay'])}. Расчёт без учёта льгот; ставки — в настройках.")
        row = {"counterparty": svc["display"], "purpose": f"Взносы ИП в ФСЗН за {d['year']} год",
               "amount": d["to_pay"], "due": d["deadline"]}
        yield from confirm_card(self.runtime, t, session, draft, [row], [], None, [])

    def _erip(self, t: Turn, session: Session, msg: str, choice_id: str | None = None) -> Iterator[dict]:
        yield t.router("платёж через ЕРИП")
        yield t.ev.plan(["Найти услугу в ЕРИП и выставленную сумму", "Проверить баланс и лимиты",
                         "Подготовить платёж и отдать вам на подтверждение"])
        if choice_id:
            svc = t.ctx.bank.erip_service(choice_id)
            t.ctx.remember(svc["to_pay"])
            yield t.ev.step(t.next_id(), "api", "Поиск услуги в ЕРИП", f"выбрано: {svc['display']}",
                            detail=t.ctx.bank.last_call.detail(), ms=t.ctx.bank.last_call.ms)
            services = [svc]
        else:
            found = yield from t.tool("find_erip", query=msg)
            services = found.data
        if not services:
            raise ToolError("NOT_FOUND", "не нашёл такую услугу среди ваших платежей в ЕРИП")
        if len(services) > 1:
            session.pending = {"intent": "erip", "text": msg}
            yield t.ev.clarify("Какую услугу оплатить?",
                               [{"id": s["id"], "label": f"{s['name']} — к оплате {fmt_byn(s['to_pay'])}"}
                                for s in services])
            return
        svc = services[0]
        amount = nlp.amount(msg) if not choice_id else None
        amount = amount or money(svc["to_pay"])
        if amount <= 0:
            yield from t.say(f"По услуге «{svc['name']}» сейчас нет суммы к оплате.")
            return
        t.ctx.remember(amount)
        purpose = f"{svc['name']}, {svc['account']}"
        draft = yield from t.tool("prepare_payment", items=[
            {"erip_service_id": svc["id"], "amount": to_str(amount), "purpose": purpose}])
        yield t.log(f"Агент подготовил платёж через ЕРИП: {svc['name']} на {fmt_byn(amount)}")
        yield from t.say(f"Подготовил платёж через ЕРИП: {svc['name']} (код услуги {svc['code']}, {svc['account']}) "
                         f"на {fmt_byn(amount)}. После оплаты на счёте останется "
                         f"{fmt_byn(draft.data['balance_after'])}.")
        row = {"counterparty": svc["display"], "purpose": purpose, "amount": to_str(amount)}
        yield from confirm_card(self.runtime, t, session, draft, [row], [], None, [])

    def _pay(self, t: Turn, session: Session, msg: str, choice_id: str | None = None,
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
            yield t.ev.step(t.next_id(), "api", "Поиск получателя", f"выбран: {cp['display']}",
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
        yield from confirm_card(self.runtime, t, session, draft, [row], [], None, checked.data["warnings"])

def _ddmm(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}"
