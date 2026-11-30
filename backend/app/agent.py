import json
import re
from decimal import Decimal, InvalidOperation
from time import perf_counter
from uuid import uuid4

from pydantic import ValidationError

from .audit import Audit
from .bank import ACCOUNT, Bank, display
from .contracts import (
    AccountRequest, BankError, ConfirmRequest, CounterpartyRequest, DraftRequest, PaymentRequest,
    SearchRequest, TransactionsRequest,
)
from .providers import AMOUNT_ONLY, INJECTION, PAID_REQUEST, MockProvider, clean_number
from .store import json_data, now

CONFIRMATION = re.compile(r"(?:да|да,?\s+подтверждаю|подтверждаю|подтвердить|подтверждаю\s+плат[её]ж)[.!]?", re.I)
DECLINE = re.compile(r"(?:нет|нет,?\s+отмена|отмена|отмени|отменить|не подтверждаю)[.!]?", re.I)
ADD_COUNTERPARTY = re.compile(r"добавь(?:те)?\s+контрагента\s+(.+?)\s*,?\s*УНП\s+([^\s,;]+)\s*[,;]?\s*IBAN\s+(.+)", re.I)
DEMO_TAX = {"demo_income": (Decimal("0.06"), "Демо · с выручки"), "demo_profit": (Decimal("0.12"), "Демо · с прибыли")}
STATE_GRAPH = {
    "intent": {"intent", "gather", "done", "failed"},
    "gather": {"intent", "gather", "validate", "done", "failed"},
    "validate": {"confirm", "failed"},
    "confirm": {"intent", "execute", "done", "failed"},
    "execute": {"done", "failed"},
    "done": {"intent", "done"},
    "failed": {"intent", "done"},
}


def stopped(conn):
    return conn.execute("SELECT value FROM settings WHERE key='stopped'").fetchone()["value"] == "true"


def tax_mode(conn):
    return conn.execute("SELECT value FROM settings WHERE key='tax_mode'").fetchone()["value"]


def message(text, **extra):
    return {"text": text, **extra}


def owned_conversation(conn, role, conversation_id):
    row = conn.execute("SELECT * FROM conversations WHERE id=? AND role=?", (conversation_id, role)).fetchone()
    if row is None:
        raise BankError("CONVERSATION_NOT_FOUND", "Диалог не найден для этой роли.", status=404)
    return row


def history(conn, role, conversation_id):
    row = owned_conversation(conn, role, conversation_id)
    messages = [{**json.loads(item["content"]), "speaker": item["speaker"], "created_at": item["created"]} for item in conn.execute(
        "SELECT speaker,content,created FROM messages WHERE conversation_id=? ORDER BY id", (conversation_id,),
    )]
    return {"conversation_id": conversation_id, "state": row["state"], "messages": messages}


def decimal_value(value, *, reserve=False):
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or not reserve and amount == 0 or amount > 999_999_999 or amount.as_tuple().exponent < -2:
            raise InvalidOperation
        return amount
    except (InvalidOperation, ValueError):
        if reserve:
            raise BankError("INVALID_RESERVE", "Минимальный остаток должен быть неотрицательной суммой с точностью до копеек.") from None
        raise BankError("INVALID_AMOUNT", "Введите положительную сумму с точностью до двух знаков после запятой.") from None


class Agent:
    def __init__(self, conn, provider, role, key, conversation_id=None):
        self.conn, self.provider, self.role = conn, provider, role
        self.id = conversation_id or uuid4().hex
        if conversation_id:
            row = owned_conversation(conn, role, self.id)
            self.state, self.pending = row["state"], json.loads(row["pending"])
        else:
            self.state, self.pending = "intent", {}
            self.conn.execute("INSERT INTO conversations VALUES (?,?,?,?,?)", (self.id, role, self.state, "{}", now()))
        self.bank = Bank(conn, role, self.id)
        self.audit = Audit(conn, self.id, key, role, provider.metadata()["model"])

    def transition(self, next_state, decision):
        previous = self.state
        if next_state not in STATE_GRAPH[previous]:
            raise RuntimeError(f"Forbidden transition: {previous} -> {next_state}")
        self.state = next_state
        self.audit.step(next_state, "transition", {"from": previous}, {"to": next_state}, decision)

    def tool(self, name, request, fn, decision):
        arguments = request.model_dump(mode="json") if request else {}
        started = perf_counter()
        try:
            result = fn(request) if request else fn()
        except BankError as error:
            self.audit.step(self.state, name, arguments, error.payload(), decision, outcome="error",
                            duration_ms=round((perf_counter() - started) * 1000, 3))
            raise
        self.audit.step(self.state, name, arguments, result, decision,
                        duration_ms=round((perf_counter() - started) * 1000, 3))
        return result

    def save(self, speaker, content):
        created = now()
        self.conn.execute("INSERT INTO messages(conversation_id,speaker,content,created) VALUES (?,?,?,?)",
                          (self.id, speaker, json_data(content), created))
        return created

    def reply(self, reply, user_message=None):
        user_timestamp = self.save("user", message(user_message)) if user_message else None
        timestamp = self.save("assistant", reply)
        self.conn.execute("UPDATE conversations SET state=?,pending=?,updated=? WHERE id=?",
                          (self.state, json_data(self.pending), now(), self.id))
        return {"conversation_id": self.id, "state": self.state,
                "reply": {**reply, "created_at": timestamp}, "user_timestamp": user_timestamp}

    def error_reply(self, error):
        self.audit.step(self.state, "error", {}, error.payload(), "Сообщить пользователю об ошибке", outcome="error")
        if self.state not in {"failed", "done"}:
            self.transition("failed", "Остановить цепочку")
        self.pending = {}
        return message(error.message, status="error", error=error.payload())

    def chat(self, text):
        try:
            reply = self._interpret(text)
        except BankError as error:
            reply = self.error_reply(error)
        except ValidationError as error:
            fields = [{"field": ".".join(map(str, item["loc"])), "type": item["type"]} for item in error.errors()]
            reply = self.error_reply(BankError("INVALID_SCENARIO_DATA", "Проверьте длину и формат суммы или реквизитов.",
                                               fields=fields))
        return self.reply(reply, text)

    def _interpret(self, text):
        if INJECTION.search(text):
            self.audit.step(self.state, "input_guard", {}, {"code": "UNSAFE_INSTRUCTION"},
                            "Отклонить инструкцию об изменении правил", outcome="error")
            return message("Запрос содержит команду об изменении правил. Опишите нужную банковскую операцию.",
                           status="error", error={"code": "UNSAFE_INSTRUCTION", "details": {}})
        if CONFIRMATION.fullmatch(text) or DECLINE.fullmatch(text):
            if self.state == "gather" and DECLINE.fullmatch(text):
                self.transition("done", "Пользователь прекратил подготовку черновика")
                self.pending = {}
                return message("Подготовка прекращена.", status="info")
            if self.state != "confirm":
                return message("Нет черновика, ожидающего подтверждения.", status="info")
            payment_id = self.pending["payment_id"]
            if CONFIRMATION.fullmatch(text):
                if stopped(self.conn):
                    return message("ИИ остановлен. Для ручного подтверждения используйте кнопку на карточке.", status="info")
                return self._confirm(payment_id)
            return self._decline(payment_id)
        added = ADD_COUNTERPARTY.fullmatch(text)
        if added:
            if stopped(self.conn):
                return message("ИИ остановлен. Добавление через чат приостановлено.", status="info")
            self.transition("intent", "Распознано явное добавление контрагента")
            self.pending = {}
            self.transition("gather", "Проверить реквизиты нового контрагента")
            counterparty = self.tool("create_counterparty", CounterpartyRequest(name=added[1], unp=added[2], iban=added[3]),
                                     self.bank.create_counterparty, "Сохранить контрагента в справочнике")
            self.transition("done", "Контрагент добавлен")
            return message(f"Контрагент «{counterparty['name']}» добавлен. Теперь можно подготовить платёж.", status="success")
        if self.state == "confirm" and not PAID_REQUEST.search(text) and not re.search(
            r"баланс|остаток|выписк|операци|кто|расход|налог|взнос|прогноз", text, re.I,
        ):
            payment = self.bank.get_payment_status(PaymentRequest(payment_id=self.pending["payment_id"]))
            return message("Черновик ожидает решения. Подтвердите его или откажитесь.", payment=payment, actionable=True, status="info")
        if self.state == "gather" and not PAID_REQUEST.search(text) and self.pending.get("waiting") in {"choice", "query", "amount", "unknown"}:
            return self._continue(text)
        self.transition("intent", "Распознать запрос пользователя")
        self.pending = {}
        paused = stopped(self.conn)
        started = perf_counter()
        inference = (MockProvider() if paused else self.provider).interpret(text)
        self.audit.model, self.audit.usage = inference.model, inference.token_usage
        plan = inference.plan
        self.audit.step("intent", "submit_intent", {}, plan.model_dump(mode="json"), "Выбрать банковский сценарий",
                        duration_ms=round((perf_counter() - started) * 1000, 3))
        if plan.intent == "payment":
            if paused:
                raise BankError("AI_STOPPED", "ИИ остановлен. Создание черновиков приостановлено.")
            self.transition("gather", "Собрать данные для платежа")
            reserve = str(decimal_value(plan.reserve, reserve=True)) if plan.reserve else "0"
            lines = [line.model_dump() for line in plan.items] or [{"query": "", "amount": "", "purpose": "", "method": "transfer"}]
            self.pending = {"lines": lines, "reserve": reserve, "index": 0, "waiting": ""}
            return self._gather()
        return self._read(plan.intent, plan.days)

    def _read(self, intent, days):
        if intent == "unknown":
            self.transition("done", "Показать доступные сценарии")
            return message("Можно проверить баланс, посмотреть выписку или подготовить платёж. Попробуйте «Покажи выписку за неделю».", status="info")
        self.transition("gather", "Получить данные банка")
        account = AccountRequest(account_id=ACCOUNT)
        entries = TransactionsRequest(account_id=ACCOUNT, days=days, limit=100 if intent != "statement" else (50 if days else 8))
        if intent == "balance":
            accounts = self.tool("get_accounts", None, self.bank.get_accounts, "Найти расчётный счёт")
            account = AccountRequest(account_id=accounts[0]["id"])
            balance = self.tool("get_balance", account, self.bank.get_balance, "Показать доступный остаток")
            reply = message(f"На основном расчётном счёте доступно {display(balance['balance'])}.", account=balance)
        elif intent == "statement":
            rows = self.tool("get_recent_transactions", entries, self.bank.get_recent_transactions, "Подготовить выписку")
            title = f"Выписка за {days} дн." if days else "Последние операции"
            reply = message(title if rows else "За этот период операций нет.", transactions=rows)
        elif intent == "leaders":
            rows = self.tool("get_largest_payers", entries, self.bank.leaders, "Сгруппировать поступления по отправителю")
            reply = message("Крупнейшие плательщики по сумме поступлений." if rows else "За этот период поступлений нет.",
                            ranking=rows)
        elif intent == "spending":
            entries = entries.model_copy(update={"days": days or 30})
            rows = self.tool("get_spending_categories", entries, self.bank.spending, "Сгруппировать расходы")
            reply = message(f"Расходы по категориям за {entries.days} дн.", chart=rows)
        else:
            from .planning import project
            reply = message(**self.tool(intent, None, lambda: project(self.conn, self.bank, intent), "Рассчитать по данным симулятора"))
        self.transition("done", "Ответить по данным банка")
        return reply

    def _continue(self, text):
        if stopped(self.conn):
            return message("ИИ остановлен. Черновики и подготовка платежей приостановлены.", status="info")
        state = self.pending
        index = state["index"]
        line = state["lines"][index]
        if state["waiting"] == "choice":
            choices = state["choices"]
            if text.isascii() and text.isdecimal() and len(text) <= 2 and 1 <= int(text) <= len(choices):
                return self._select(choices[int(text) - 1]["id"])
            matches = [item for item in choices if text.casefold() in {item["name"].casefold(), item["unp"]}]
            if len(matches) == 1:
                return self._select(matches[0]["id"])
            return message("Выберите получателя из списка или отправьте его номер.", status="info", choices=choices)
        if state["waiting"] == "amount":
            amount = AMOUNT_ONLY.fullmatch(text)
            if not amount:
                return message("Укажите только сумму, например «1 200,50 BYN».", status="info")
            line["amount"] = clean_number(amount[1])
        else:
            line["query"] = text[:200]
        return self._gather()

    def _gather(self):
        state = self.pending
        for index in range(state["index"], len(state["lines"])):
            state["index"] = index
            line = state["lines"][index]
            prefix = f"Платёж {index + 1} из {len(state['lines'])}. " if len(state["lines"]) > 1 else ""
            if not line["amount"]:
                state["waiting"] = "amount"
                return message(prefix + "Какую сумму нужно перечислить?", status="info")
            line["amount"] = str(decimal_value(line["amount"]))
            if not line["query"]:
                state["waiting"] = "query"
                return message(prefix + "Кому перечислить деньги? Укажите название, УНП или IBAN.", status="info")
            if not line.get("counterparty_id"):
                args = SearchRequest(query=line["query"])
                choices = self.tool("search_counterparty", args, self.bank.search_counterparty, "Найти получателя")
                if line.get("requisites_iban"):
                    by_iban = self.tool("search_counterparty", SearchRequest(query="IBAN " + line["requisites_iban"]),
                                        self.bank.search_counterparty, "Сопоставить получателя по УНП и IBAN")
                    matching = {item["id"] for item in by_iban}
                    choices = [item for item in choices if item["id"] in matching]
                    if not choices:
                        raise BankError("REQUISITES_MISMATCH", "УНП и IBAN должны относиться к одному получателю.")
                if len(choices) > 1:
                    state.update(waiting="choice", choices=choices)
                    return message(prefix + "Найдено несколько совпадений. Уточните получателя.", status="info", choices=choices)
                if not choices:
                    state["waiting"] = "unknown"
                    return message(prefix + "Контрагент не найден. Уточните название или отправьте «Добавь контрагента Название, УНП 123456789, IBAN BY…». Можно отменить черновик.", status="info", cancel=True)
                line["counterparty_id"] = choices[0]["id"]
        items = [{"counterparty_id": item["counterparty_id"], "amount": item["amount"],
                  "purpose": item["purpose"] or ("Платёж через ЕРИП" if item["method"] == "erip" else "Оплата"),
                  "method": item["method"]} for item in state["lines"]]
        args = DraftRequest(account_id=ACCOUNT, items=items, reserve=state["reserve"])
        return self._prepare(args)

    def prepare_recurring_payment(self, name, request):
        self.transition("gather", "Сработало подтверждённое правило расписания")
        return self.reply(self._prepare(request), f"Правило автоплатежа · {name}")

    def _prepare(self, args):
        payment = self.tool("create_payment_draft", args, self.bank.create_payment_draft, "Сохранить черновик")
        self.transition("validate", "Проверить лимит, деньги и минимальный остаток")
        try:
            payment["validation"] = self.tool("validate_payment", PaymentRequest(payment_id=payment["id"]),
                                              self.bank.validate_payment, "Проверить условия операции")
        except BankError as error:
            reply = self.error_reply(error)
            return {**reply, "text": reply["text"] + " Отправьте новый запрос с другой суммой или условием.", "payment": payment}
        self.transition("confirm", "Запросить явное подтверждение")
        self.pending = {"payment_id": payment["id"]}
        warnings = []
        if payment["total"] >= 300_000:
            warnings.append("Сумма от 3 000 BYN. Проверьте назначение и реквизиты.")
        if any(item["amount"] > 100_000 and item["method"] == "erip" for item in payment["items"]):
            warnings.append("Сумма платежа через ЕРИП превышает 1 000 BYN.")
        kind = "Пакет подготовлен." if len(payment["items"]) > 1 else "Платёж подготовлен."
        return message(kind + " Проверьте реквизиты и подтвердите операцию.", payment=payment,
                       actionable=True, warnings=warnings, status="info")

    def _select(self, target):
        if self.state != "gather" or self.pending.get("waiting") != "choice":
            raise BankError("CHOICE_EXPIRED", "Этот выбор больше не актуален.", status=409)
        if not any(choice["id"] == target for choice in self.pending["choices"]):
            raise BankError("CHOICE_INVALID", "Выберите получателя из выданного списка.", status=409)
        self.pending["lines"][self.pending["index"]]["counterparty_id"] = target
        self.audit.step(self.state, "select_counterparty", {"id": target}, {}, "Принять выбор пользователя")
        return self._gather()

    def _pending_payment(self, target):
        if self.state != "confirm" or self.pending.get("payment_id") != target:
            raise BankError("CONFIRMATION_EXPIRED", "Этот черновик больше не ожидает решения.", status=409)
        return PaymentRequest(payment_id=target)

    def _confirm(self, target):
        request = self._pending_payment(target)
        token = self.bank.issue_confirmation_token(request)
        self.transition("execute", "Получено явное подтверждение пользователя")
        try:
            payment = self.tool("confirm_payment", ConfirmRequest(payment_id=target, confirmation_token=token),
                                self.bank.confirm_payment, "Повторно проверить условия и провести списание")
        except BankError as error:
            payment = self.bank.get_payment_status(request)
            return {**self.error_reply(error), "payment": payment}
        self.transition("done", "Получен результат банка")
        self.pending = {}
        text = "Пакет выполнен." if len(payment["items"]) > 1 else "Платёж выполнен."
        return message(f"{text} Остаток на счёте {display(payment['total_after'])}.", payment=payment, status="success")

    def _decline(self, target):
        request = self._pending_payment(target)
        payment = self.tool("decline_payment", request, self.bank.decline_payment, "Сохранить черновик без списания")
        self.transition("done", "Отказ пользователя принят")
        self.pending = {}
        return message("Операция отменена пользователем. Черновик сохранён.", payment=payment, status="info")

    def action(self, action, target):
        try:
            if action == "confirm":
                reply = self._confirm(target)
            elif action == "decline":
                reply = self._decline(target)
            elif action == "select":
                if stopped(self.conn):
                    raise BankError("AI_STOPPED", "ИИ остановлен. Подготовка черновика приостановлена.", status=409)
                reply = self._select(target)
            elif self.state == "gather" and target == self.id:
                self.transition("done", "Пользователь прекратил подготовку черновика")
                self.pending = {}
                reply = message("Подготовка прекращена.", status="info")
            else:
                raise BankError("CHOICE_EXPIRED", "Это действие больше не актуально.", status=409)
        except BankError as error:
            if error.status == 409:
                raise
            reply = self.error_reply(error)
        return self.reply(reply)
