"""Агент на модели: цикл «модель → инструмент → результат → модель».

Модель видит только инструменты из MODEL_TOOLS. Подтверждения платежа среди них нет.
Каждый вызов инструмента — шаг в UI; ответ модели проходит ту же пост-проверку сумм, что и у заглушки.
"""

import inspect
import json
from collections.abc import Generator, Iterator
from dataclasses import dataclass, field
from decimal import Decimal

from ipcore.config import Settings
from ipcore.money import money, to_str

from agent.bank_client import BankClient
from agent.events import AuditLog, Events
from agent.llm.client import ChatClient, LLMError
from agent.llm.prompt import system_prompt
from agent.providers.base import Runtime, Session
from agent.providers.turn import Turn, confirm_card
from agent.tools import ToolContext, ToolError, ToolResult, bar_chart

HISTORY_LIMIT = 6  # последних реплик диалога, которые помнит модель

# Что модель решила сделать — по-русски для панели шагов.
MODEL_TOOL_TITLES = {
    "get_account_summary": "узнать баланс и счета",
    "find_counterparty": "найти получателя",
    "find_erip_service": "найти услугу в ЕРИП",
    "fszn_calc": "посчитать взносы в ФСЗН",
    "get_transactions": "посмотреть выписку",
    "spend_by_category": "посчитать расходы",
    "incoming_summary": "посчитать поступления",
    "plan_invoice_payment": "подобрать счета к оплате",
    "prepare_payment": "подготовить платёж",
    "ask_user": "задать уточняющий вопрос",
}


def _fn(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {}, "required": required or []},
    }}


_DATE = {"type": "string", "description": "дата ГГГГ-ММ-ДД"}
_MONEY = {"type": "string", "description": "сумма строкой, например \"1500.00\""}

MODEL_TOOLS = [
    _fn("get_account_summary", "Баланс счёта и список неоплаченных счетов поставщиков."),
    _fn("find_counterparty", "Найти получателя по фамилии, торговому названию или УНП. Может вернуть несколько.",
        {"query": {"type": "string", "description": "фамилия, название или УНП, например «Иванов»"}}, ["query"]),
    _fn("find_erip_service", "Найти услугу ЕРИП, которую оплачивает ИП (интернет, связь, коммунальные, "
        "электроэнергия): код услуги, лицевой счёт и сумма к оплате.",
        {"query": {"type": "string", "description": "что оплатить, например «интернет»"}}, ["query"]),
    _fn("fszn_calc", "Посчитать взносы ИП в ФСЗН за год (35 % дохода, не больше 35 % от 12 МЗП) и срок уплаты. "
        "Платить через ЕРИП: найти услугу «ФСЗН» через find_erip_service.",
        {"year": {"type": "integer"}}),
    _fn("get_transactions", "Операции по счёту с фильтрами.",
        {"date_from": _DATE, "date_to": _DATE, "direction": {"type": "string", "enum": ["in", "out"]},
         "category": {"type": "string"}, "counterparty_id": {"type": "string"}}),
    _fn("spend_by_category", "Сумма расходов за период, можно по категории "
        "(Аренда, Полиграфия, Хостинг и IT, Доставка, Реклама, Ремонт, Дизайн, Комиссии банка).",
        {"category": {"type": "string"}, "date_from": _DATE, "date_to": _DATE}),
    _fn("incoming_summary", "Поступления за период и главные плательщики.",
        {"date_from": _DATE, "date_to": _DATE}, ["date_from", "date_to"]),
    _fn("plan_invoice_payment", "Подобрать неоплаченные счета к оплате так, чтобы на счёте осталось не меньше "
        "min_balance. Проверяет получателей. Возвращает выбранные и перенесённые счета.",
        {"min_balance": _MONEY}, ["min_balance"]),
    _fn("prepare_payment", "Подготовить черновик платежа (одного или нескольких). Деньги НЕ списываются: "
        "пользователь подтвердит кнопкой.",
        {"items": {"type": "array", "items": {"type": "object", "properties": {
            "counterparty_id": {"type": "string", "description": "получатель; для ЕРИП не нужен"},
            "erip_service_id": {"type": "string", "description": "услуга ЕРИП вместо получателя"},
            "amount": _MONEY, "purpose": {"type": "string"},
            "invoice_id": {"type": "string"}}, "required": ["amount", "purpose"]}},
         "min_balance": _MONEY}, ["items"]),
    _fn("ask_user", "Задать пользователю уточняющий вопрос, когда запрос неоднозначен.",
        {"question": {"type": "string"},
         "options": {"type": "array", "items": {"type": "object", "properties": {
             "id": {"type": "string"}, "label": {"type": "string"}}, "required": ["id", "label"]}}},
        ["question"]),
]

Exec = Generator[dict, None, object]


@dataclass
class _State:
    """Что накопилось за ответ и нужно для карточки подтверждения."""
    invoices: dict[str, dict] = field(default_factory=dict)
    raw_comments: dict[str, str] = field(default_factory=dict)
    warnings: list[dict] = field(default_factory=list)
    skipped: list[tuple[dict, str]] = field(default_factory=list)
    reserve: Decimal | None = None
    draft: ToolResult | None = None
    rows: list[dict] = field(default_factory=list)
    asked: bool = False
    chart: dict | None = None


class LLMAgent:
    name = "llm"

    def __init__(self, settings: Settings, audit: AuditLog, runtime: Runtime, client: ChatClient,
                 max_steps: int = 8):
        self.settings, self.audit, self.runtime = settings, audit, runtime
        self.client, self.max_steps = client, max_steps

    def handle(self, bank: BankClient, session: Session, message: str, choice_id: str | None) -> Iterator[dict]:
        t = Turn(ToolContext(bank, self.settings), Events(), self.audit)
        yield t.log(f"Запрос: «{message.strip()[:120]}»", "user")
        yield from t.run(lambda: self._loop(t, session, message.strip(), choice_id))

    # --- цикл ----------------------------------------------------------------------

    def _loop(self, t: Turn, session: Session, message: str, choice_id: str | None) -> Iterator[dict]:
        account = t.ctx.bank.account()
        user_text = message if not choice_id else f"{message} (выбран вариант id={choice_id})"
        history = session.history[-HISTORY_LIMIT:]
        messages = [{"role": "system", "content": system_prompt(self.settings.today, account["name"])},
                    *history, {"role": "user", "content": user_text}]
        state = _State()

        for _ in range(self.max_steps):
            try:
                reply = self.client.complete(messages, MODEL_TOOLS)
            except LLMError as exc:
                yield from t.error("MODEL_UNAVAILABLE", f"Модель не ответила: {exc}")
                return
            calls = reply.get("tool_calls") or []
            names = ", ".join(MODEL_TOOL_TITLES.get(c["function"]["name"], c["function"]["name"]) for c in calls)
            yield t.ev.step(t.next_id(), "llm", "Модель решила", names or "ответить пользователю",
                            ms=self.client.last_ms,
                            detail="вызовы: " + ", ".join(c["function"]["name"] for c in calls) if calls else None)
            if not calls:
                text = (reply.get("content") or "").strip() or "Готово."
                yield from t.say(text, chart=state.chart)
                if state.draft:
                    yield from confirm_card(self.runtime, t, session, state.draft, state.rows, state.skipped,
                                            state.reserve, state.warnings)
                session.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": text}]
                return
            messages.append({"role": "assistant", "content": reply.get("content"), "tool_calls": calls})
            for call in calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = yield from self._execute(t, state, name, args)
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": json.dumps(result, ensure_ascii=False)})
                if state.asked:
                    session.history += [{"role": "user", "content": user_text}]
                    return
        yield from t.error("AGENT_LOOP_LIMIT", "Агент не уложился в лимит шагов. Сформулируйте запрос проще.")

    # --- инструменты для модели ----------------------------------------------------

    def _execute(self, t: Turn, state: _State, name: str, args: dict) -> Exec:
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None:
            return {"error": "UNKNOWN_TOOL", "message": f"нет инструмента {name}"}
        try:
            inspect.signature(handler).bind(t, state, **args)
        except TypeError as exc:  # модель передала не те аргументы — сообщаем ей, не падаем
            return {"error": "BAD_ARGUMENTS", "message": str(exc)}
        return (yield from handler(t, state, **args))

    def _tool_get_account_summary(self, t: Turn, state: _State) -> Exec:
        bal = yield from t.tool("get_balance")
        inv = yield from t.tool("get_invoices")
        self._remember_invoices(state, inv)
        total = sum((money(i["amount"]) for i in inv.data), Decimal("0"))
        return {"balance": bal.data["available"], "unpaid_count": len(inv.data), "unpaid_total": to_str(total),
                "invoices": [{k: i[k] for k in ("id", "number", "counterparty", "counterparty_id", "purpose",
                                                "amount", "due", "comment")} for i in inv.data]}

    def _tool_find_counterparty(self, t: Turn, state: _State, query: str) -> Exec:
        res = yield from t.tool("find_counterparty", query=query)
        return [{"id": c["id"], "name": c["display"], "note": c["note"], "kind": c["kind"]} for c in res.data]

    def _tool_find_erip_service(self, t: Turn, state: _State, query: str) -> Exec:
        res = yield from t.tool("find_erip", query=query)
        return [{k: s[k] for k in ("id", "code", "name", "account", "to_pay")} for s in res.data]

    def _tool_fszn_calc(self, t: Turn, state: _State, year: int | None = None) -> Exec:
        res = yield from t.tool("fszn_calc", year=year)
        return res.data

    def _tool_get_transactions(self, t: Turn, state: _State, **filters) -> Exec:
        res = yield from t.tool("get_transactions", **filters)
        rows = res.data[-50:]
        t.ctx.remember(*[r["amount"] for r in rows])
        return {"count": len(res.data), "shown": len(rows), "items": rows}

    def _tool_spend_by_category(self, t: Turn, state: _State, category: str | None = None,
                                date_from: str | None = None, date_to: str | None = None) -> Exec:
        res = yield from t.tool("spend_by_category", category=category, date_from=date_from, date_to=date_to)
        if not category:
            state.chart = bar_chart("Расходы по категориям", res.data["by_category"])
        return res.data

    def _tool_incoming_summary(self, t: Turn, state: _State, date_from: str, date_to: str) -> Exec:
        res = yield from t.tool("incoming_summary", date_from=date_from, date_to=date_to)
        return res.data

    def _tool_plan_invoice_payment(self, t: Turn, state: _State, min_balance: str) -> Exec:
        state.reserve = money(min_balance)
        bal = yield from t.tool("get_balance")
        inv = yield from t.tool("get_invoices")
        self._remember_invoices(state, inv)
        invoices = inv.data
        checked = yield from t.tool("check_counterparties", "Проверка получателей",
                                    counterparty_ids=[i["counterparty_id"] for i in invoices],
                                    invoices=invoices, raw_comments=state.raw_comments)
        state.warnings = checked.data["warnings"]
        exclude = {i["id"]: "неверные реквизиты получателя" for i in invoices
                   if i["counterparty_id"] in checked.data["invalid"]}
        plan = yield from t.tool("plan_invoices", "Расчёт и выбор счетов", invoices=invoices,
                                 balance=bal.data["available"], min_balance=to_str(state.reserve), exclude=exclude)
        state.skipped = [(state.invoices[s["invoice_id"]], s["reason"]) for s in plan.data["skipped"]]
        chosen = [state.invoices[i] for i in plan.data["chosen"]]
        return {
            "balance": bal.data["available"], "available": plan.data["available"],
            "chosen": [{"invoice_id": i["id"], "number": i["number"], "counterparty_id": i["counterparty_id"],
                        "counterparty": i["counterparty"], "amount": i["amount"], "purpose": i["purpose"]}
                       for i in chosen],
            "skipped": [{"number": i["number"], "counterparty": i["counterparty"], "amount": i["amount"],
                         "reason": r} for i, r in state.skipped],
            "total": plan.data["total"], "balance_after": plan.data["balance_after"],
            "shortfall": plan.data["shortfall"], "warnings": [w["text"] for w in state.warnings],
        }

    def _tool_prepare_payment(self, t: Turn, state: _State, items: list[dict],
                              min_balance: str | None = None) -> Exec:
        if min_balance is not None:
            state.reserve = money(min_balance)
        if any(i.get("invoice_id") for i in items) and not state.invoices:
            inv = yield from t.tool("get_invoices")
            self._remember_invoices(state, inv)
        invoices = [state.invoices[i["invoice_id"]] for i in items if i.get("invoice_id") in state.invoices]
        people = [i for i in items if i.get("counterparty_id")]
        if people and not state.warnings:
            checked = yield from t.tool(
                "check_counterparties", "Проверка получателей", counterparty_ids=[i["counterparty_id"] for i in people],
                invoices=invoices, raw_comments=state.raw_comments,
                amounts={i["counterparty_id"]: i["amount"] for i in people if not i.get("invoice_id")})
            if checked.data["invalid"]:
                bad = next(c for c in checked.checks if not c.ok and c.blocking)
                raise ToolError(bad.code, bad.text)
            state.warnings = checked.data["warnings"]
        keys = ("counterparty_id", "erip_service_id", "amount", "purpose", "invoice_id")
        clean = [{k: i[k] for k in keys if i.get(k)} for i in items]
        draft = yield from t.tool("prepare_payment", f"Подготовка {len(clean)} платежей" if len(clean) > 1 else None,
                                  items=clean, min_balance=to_str(state.reserve or 0))
        state.draft = draft
        state.rows = [{
            "counterparty_id": d["counterparty_id"], "counterparty": d["counterparty"], "purpose": d["purpose"],
            "number": d.get("invoice_number"), "amount": d["amount"],
            "due": state.invoices.get(d.get("invoice_id") or "", {}).get("due"),
        } for d in draft.private["draft"]["items"]]
        yield t.log(f"Агент подготовил черновик платежа на {draft.data['total']} BYN")
        return {"draft_id": draft.data["draft_id"], "total": draft.data["total"],
                "balance_after": draft.data["balance_after"], "status": "ждёт подтверждения пользователем"}

    def _tool_ask_user(self, t: Turn, state: _State, question: str, options: list[dict] | None = None) -> Exec:
        state.asked = True
        yield t.ev.clarify(question, [{"id": str(o["id"]), "label": str(o["label"])} for o in options or []])
        yield t.log("Агент попросил уточнение")
        return {"status": "вопрос задан"}

    @staticmethod
    def _remember_invoices(state: _State, inv: ToolResult) -> None:
        state.invoices.update({i["id"]: i for i in inv.data})
        state.raw_comments.update(inv.private.get("raw_comments", {}))
