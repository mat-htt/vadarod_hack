"""Общая механика одного ответа агента: шаги, ошибки, проверка ответа, карточка подтверждения.

Её используют и сценарная заглушка, и провайдер с моделью — поэтому UI видит одинаковые события.
"""

from collections.abc import Callable, Generator, Iterator
from decimal import Decimal

from ipcore.money import fmt_byn, to_str

from agent.bank_client import BankAPIError
from agent.events import AuditLog, Events
from agent.guard.verify import verify_amounts
from agent.providers.base import DraftInfo, Runtime, Session
from agent.tools import TOOL_TITLES, TOOLS, ToolContext, ToolError, ToolResult

ERROR_OPTIONS = {
    "INSUFFICIENT_FUNDS": ["Уменьшить сумму", "Оплатить часть счетов", "Дождаться поступлений и повторить"],
    "INVALID_UNP": ["Запросить у получателя верный УНП", "Выбрать другого получателя"],
    "INVALID_IBAN": ["Запросить у получателя верный IBAN", "Выбрать другого получателя"],
    "DAILY_LIMIT_EXCEEDED": ["Перенести часть платежей на завтра", "Уменьшить сумму"],
    "BANK_UNAVAILABLE": ["Повторить запрос через минуту"],
    "NOT_FOUND": ["Уточнить имя, торговое название или УНП получателя"],
    "DUPLICATE_PAYMENT": ["Проверить журнал операций"],
    "INVALID_AMOUNT": ["Указать сумму числом, например 1500"],
    "MODEL_UNAVAILABLE": ["Повторить запрос", "Переключиться на сценарный режим"],
    "AGENT_LOOP_LIMIT": ["Разбить задачу на несколько запросов"],
}
ERROR_TITLES = {
    "INSUFFICIENT_FUNDS": "Не хватает средств",
    "INVALID_UNP": "Неверный УНП получателя",
    "INVALID_IBAN": "Неверный IBAN получателя",
    "DAILY_LIMIT_EXCEEDED": "Превышен дневной лимит",
    "BANK_UNAVAILABLE": "Банк не ответил",
    "NOT_FOUND": "Получатель не найден",
}
Steps = Generator[dict, None, ToolResult]


class Turn:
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
        kind = "guard" if name in {"check_counterparties", "plan_invoices", "prepare_payment", "fszn_calc"} else "api"
        title = title or TOOL_TITLES.get(name, name)
        self.current = (step_id, kind, title)
        result = probe(self.ctx, **args)
        self.current = None
        detail = f"инструмент агента: {name}" + (f"\n\n{result.detail}" if result.detail else "")
        yield self.ev.step(step_id, result.kind, title, result.summary, result.status,
                           detail=detail, ms=result.ms, checks=[c.to_event() for c in result.checks] or None)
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

    def say(self, text: str, sources: list[dict] | None = None, chart: dict | None = None) -> Iterator[dict]:
        yield self.ev.message(text, sources, chart)
        yield self.check_answer(text)

    def log(self, text: str, kind: str = "agent") -> dict:
        self.audit.add(text, kind)
        return self.ev.audit(text)

    def error(self, code: str, reason: str) -> Iterator[dict]:
        title = ERROR_TITLES.get(code, "")
        text = reason.strip()
        if title and text.casefold().startswith(title.casefold()):
            text = text[len(title):].lstrip(" :—-")  # заголовок карточки фронт показывает сам
        yield self.ev.error(code, text[:1].upper() + text[1:], ERROR_OPTIONS.get(code, ["Попробовать ещё раз"]))
        yield self.log(f"Ошибка {code}: {reason}", "guard")

    def run(self, body: Callable[[], Iterator[dict]]) -> Iterator[dict]:
        """Выполнить ответ: деловые ошибки и сбои банка превращаются в понятные события, в конце done."""
        try:
            yield from body()
        except ToolError as exc:
            failed = self.failed_step(exc.reason, [c.to_event() for c in exc.checks] or None)
            if failed:
                yield failed
            yield from self.error(exc.code, exc.reason)
        except BankAPIError as exc:
            failed = self.failed_step(f"банк вернул ошибку {exc.code}")
            if failed:
                yield failed
            yield from self.error(exc.code, exc.message)
        yield self.ev.done()


def confirm_card(runtime: Runtime, t: Turn, session: Session, draft: ToolResult, rows: list[dict],
                 skipped: list[tuple[dict, str]], reserve: Decimal | None, warnings: list[dict]) -> Iterator[dict]:
    """Карточка подтверждения и шаг «ожидание». Токен идёт только сюда — в UI."""
    d = draft.private["draft"]
    runtime.drafts[d["draft_id"]] = DraftInfo(d["draft_id"], session.id, len(rows), d["total"])
    yield t.ev.make(
        "confirm_request", draft_id=d["draft_id"], token=draft.private["token"],
        payments=[{"counterparty": r["counterparty"], "purpose": r["purpose"], "invoice": r.get("number"),
                   "due": r.get("due"), "amount": r["amount"]} for r in rows],
        skipped=[{"counterparty": i["counterparty"], "invoice": i["number"], "amount": i["amount"],
                  "reason": reason} for i, reason in skipped],
        total=d["total"], balance_after=d["balance_after"],
        min_balance=to_str(reserve) if reserve is not None else None, warnings=warnings)
    yield t.ev.step(t.next_id(), "guard", "Ожидание подтверждения", "деньги не списаны", "running")
