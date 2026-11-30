from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import StringConstraints

from .agent import Agent, stopped
from .audit import Audit
from .bank import ACCOUNT, ROLE_LIMIT, Bank, cents, display
from .contracts import BankError, DraftRequest, Identifier, Money, SearchRequest, Write

MINSK = timezone(timedelta(hours=3))


class RuleRequest(Write):
    recipient: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    amount: Money
    interval: Literal["weekly", "monthly"]
    start_date: date


class RuleAction(Write):
    rule_id: Identifier
    action: Literal["activate", "pause"]


def today():
    return datetime.now(MINSK).date()


def rules(conn, role):
    return [dict(row) for row in conn.execute(
        """SELECT r.id,c.name,r.amount,r.purpose,r.interval,r.state,r.next_date,r.last_conversation
           FROM recurring_rules r JOIN counterparties c ON c.id=r.counterparty_id
           WHERE r.role=? ORDER BY r.next_date,r.id""", (role,),
    )]


def create_rule(conn, provider, role, body):
    if body.start_date < today():
        raise BankError("RULE_DATE_PAST", "Первый запуск правила должен быть сегодня или позже.")
    if cents(body.amount) > ROLE_LIMIT[role]:
        raise BankError("ROLE_LIMIT", f"Лимит операции — {display(ROLE_LIMIT[role])}.", limit=ROLE_LIMIT[role])
    candidates = Bank(conn, role, "").search_counterparty(SearchRequest(query=body.recipient))
    if not candidates:
        raise BankError("COUNTERPARTY_NOT_FOUND", "Контрагент для правила не найден.", status=404)
    if len(candidates) != 1:
        raise BankError("AMBIGUOUS_COUNTERPARTY", "Найдено несколько контрагентов. Укажите точный УНП или IBAN.")
    rule_id = uuid4().hex
    conn.execute(
        """INSERT INTO recurring_rules(id,role,counterparty_id,amount,purpose,interval,state,next_date,anchor_day)
           VALUES (?,?,?,?,?,?,'pending',?,?)""",
        (rule_id, role, candidates[0]["id"], cents(body.amount), body.purpose, body.interval,
         body.start_date.isoformat(), body.start_date.day),
    )
    Audit(conn, None, body.idempotency_key, role, provider.metadata()["model"]).step(
        "gather", "create_recurring_rule", {"recipient_id": candidates[0]["id"], "amount": cents(body.amount),
                                          "interval": body.interval, "date": body.start_date.isoformat()},
        {"id": rule_id}, "Предложить правило для явного подтверждения",
    )
    return {"id": rule_id, "state": "pending"}


def update_rule(conn, provider, role, body):
    current = conn.execute("SELECT id,state FROM recurring_rules WHERE id=? AND role=?", (body.rule_id, role)).fetchone()
    if current is None:
        raise BankError("RULE_NOT_FOUND", "Правило для этой роли не найдено.", status=404)
    state = "active" if body.action == "activate" else "paused"
    if body.action == "pause" and current["state"] != "active":
        raise BankError("RULE_STATE_CONFLICT", "Приостановить можно только активное правило.", status=409)
    conn.execute("UPDATE recurring_rules SET state=? WHERE id=?", (state, body.rule_id))
    Audit(conn, None, body.idempotency_key, role, provider.metadata()["model"]).step(
        "done", "update_recurring_rule", {"id": body.rule_id, "action": body.action}, {"state": state},
        "Сохранить решение пользователя по расписанию",
    )
    if state == "active":
        prepare_due(conn, provider, rule_id=body.rule_id)
    return {"id": body.rule_id, "state": state}


def next_occurrence(current, interval, on, anchor_day):
    if interval == "weekly":
        elapsed = (on - current).days
        return current + timedelta(days=(elapsed // 7 + 1) * 7)
    from calendar import monthrange
    month_index = (on.year * 12 + on.month - 1) + 1
    year, month = divmod(month_index, 12)
    return date(year, month + 1, min(anchor_day, monthrange(year, month + 1)[1]))


def prepare_due(conn, provider, *, on=None, rule_id=None):
    if stopped(conn):
        return 0
    on = on or today()
    due = conn.execute(
        """SELECT r.*,c.name FROM recurring_rules r JOIN counterparties c ON c.id=r.counterparty_id
           WHERE r.state='active' AND r.next_date<=? AND (? IS NULL OR r.id=?)
           ORDER BY r.next_date,r.id LIMIT 30""", (on.isoformat(), rule_id, rule_id),
    ).fetchall()
    for rule in due:
        scheduled = date.fromisoformat(rule["next_date"])
        occurrence = f"rule:{rule['id']}:{scheduled.isoformat()}"
        agent = Agent(conn, provider, rule["role"], occurrence)
        request = DraftRequest(account_id=ACCOUNT, items=[{
            "counterparty_id": rule["counterparty_id"], "amount": Decimal(rule["amount"]) / 100, "purpose": rule["purpose"],
        }])
        agent.prepare_recurring_payment(rule["name"], request)
        conn.execute("UPDATE recurring_rules SET next_date=?,last_conversation=? WHERE id=?",
                     (next_occurrence(scheduled, rule["interval"], on, rule["anchor_day"]).isoformat(), agent.id, rule["id"]))
    return len(due)
