import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from .contracts import (
    AccountRequest, AccountResult, BankError, ConfirmRequest, CounterpartyRequest,
    CounterpartyResult, DraftRequest, PaymentRequest, PaymentResult, PaymentValidation,
    Role, SearchRequest, TransactionResult, TransactionsRequest,
)
from .store import json_data, now, unp_value

ROLE_LIMIT = {"business_user": 2_500_000, "admin": 5_000_000}
ACCOUNT = "business"


def cents(value: Decimal):
    return int(value * 100)


def display(value: int):
    return f"{Decimal(value) / 100:,.2f}".replace(",", " ").replace(".", ",") + " BYN"


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


def normalized(value: str):
    return " ".join(re.findall(r"[\w]+", value.casefold().replace("ё", "е")))


def check_unp(value: str):
    if not re.fullmatch(r"[1-9][0-9]{8}", value) or unp_value(value[:8]) != value:
        raise BankError("INVALID_UNP", "Проверьте УНП: нужны девять цифр и корректный контрольный разряд.")


def check_iban(value: str):
    iban = "".join(value.upper().split())
    if not re.fullmatch(r"BY[0-9]{2}[A-Z]{4}[0-9]{4}[A-Z0-9]{16}", iban):
        raise BankError("INVALID_IBAN", "Проверьте формат белорусского IBAN: BY и ещё 26 символов.")
    rotated = iban[4:] + iban[:4]
    if int("".join(str(ord(c) - 55) if c.isalpha() else c for c in rotated)) % 97 != 1:
        raise BankError("INVALID_IBAN", "Проверьте контрольные цифры IBAN.")
    return iban


class Bank:
    def __init__(self, conn, role: Role, conversation_id: str):
        self.conn, self.role, self.conversation_id = conn, role, conversation_id

    def get_accounts(self):
        return [AccountResult.model_validate(dict(row)).model_dump() for row in self.conn.execute(
            "SELECT id,name,iban,balance FROM accounts ORDER BY id",
        )]

    def get_balance(self, request: AccountRequest):
        row = self.conn.execute("SELECT id,name,iban,balance FROM accounts WHERE id=?", (request.account_id,)).fetchone()
        if row is None:
            raise BankError("ACCOUNT_NOT_FOUND", "Расчётный счёт не найден.", status=404)
        return AccountResult.model_validate(dict(row)).model_dump()

    def search_counterparty(self, request: SearchRequest):
        query = request.query
        unp = re.fullmatch(r"(?:унп\s*)?([0-9]+)", query, re.I)
        iban = re.fullmatch(r"(?:iban\s*)?(by.*)", query, re.I)
        if unp:
            check_unp(unp[1])
            return self._by_requisites("unp", unp[1])
        if iban:
            return self._by_requisites("iban", check_iban(iban[1]))
        name = normalized(query)
        if not name:
            return []
        matches = []
        for row in self.conn.execute("SELECT id,name,unp,iban,category,aliases FROM counterparties ORDER BY name"):
            aliases = [normalized(row["name"]), *map(normalized, row["aliases"].split("|"))]
            if name in aliases or any(f" {name} " in f" {item} " for item in aliases):
                matches.append(CounterpartyResult.model_validate({
                    key: row[key] for key in ("id", "name", "unp", "iban", "category")
                }).model_dump())
        return matches[:12]

    def _by_requisites(self, field, value):
        column = {"unp": "unp", "iban": "iban"}[field]
        rows = self.conn.execute(
            f"SELECT id,name,unp,iban,category FROM counterparties WHERE {column}=?", (value,)
        ).fetchall()
        return [CounterpartyResult.model_validate(dict(row)).model_dump() for row in rows]

    def create_counterparty(self, request: CounterpartyRequest):
        check_unp(request.unp)
        iban = check_iban(request.iban)
        if self._by_requisites("unp", request.unp) or self._by_requisites("iban", iban):
            raise BankError("COUNTERPARTY_EXISTS", "Контрагент с такими реквизитами уже есть.")
        counterparty = {"id": uuid4().hex, "name": request.name, "unp": request.unp, "iban": iban, "category": "Прочие"}
        self.conn.execute("INSERT INTO counterparties VALUES (?,?,?,?,?,?,0)",
                          (*counterparty.values(), normalized(request.name)))
        return CounterpartyResult.model_validate(counterparty).model_dump()

    def get_recent_transactions(self, request: TransactionsRequest):
        self.get_balance(request)
        since = (datetime.now(UTC) - timedelta(days=request.days)).isoformat() if request.days else ""
        return [TransactionResult.model_validate(dict(row)).model_dump() for row in self.conn.execute(
            """SELECT id,date,name,amount,category,purpose FROM transactions
               WHERE account_id=? AND date>=? ORDER BY date DESC,id DESC LIMIT ?""",
            (request.account_id, since, request.limit),
        )]

    def leaders(self, request: TransactionsRequest):
        self.get_balance(request)
        since = (datetime.now(UTC) - timedelta(days=request.days)).isoformat() if request.days else ""
        return [dict(row) for row in self.conn.execute(
            """SELECT name,SUM(amount) AS amount FROM transactions
               WHERE account_id=? AND date>=? AND amount>0 GROUP BY name
               ORDER BY amount DESC,name LIMIT ?""", (request.account_id, since, request.limit),
        )]

    def spending(self, request: TransactionsRequest):
        self.get_balance(request)
        since = (datetime.now(UTC) - timedelta(days=request.days)).isoformat() if request.days else ""
        return [dict(row) for row in self.conn.execute(
            """SELECT category AS name,-SUM(amount) AS amount FROM transactions
               WHERE account_id=? AND date>=? AND amount<0 GROUP BY category
               ORDER BY amount DESC,name LIMIT ?""", (request.account_id, since, request.limit),
        )]

    def create_payment_draft(self, request: DraftRequest):
        self.get_balance(request)
        total = sum(cents(item.amount) for item in request.items)
        payment_id = uuid4().hex
        for item in request.items:
            row = self.conn.execute("SELECT unp,iban FROM counterparties WHERE id=?", (item.counterparty_id,)).fetchone()
            if row is None:
                raise BankError("COUNTERPARTY_NOT_FOUND", "Получатель платежа не найден.", status=404)
            check_unp(row["unp"])
            check_iban(row["iban"])
        self.conn.execute(
            """INSERT INTO payments(id,conversation_id,account_id,status,reserve,total,created)
               VALUES (?,?,?,'draft',?,?,?)""",
            (payment_id, self.conversation_id, request.account_id, cents(request.reserve), total, now()),
        )
        self.conn.executemany(
            "INSERT INTO payment_items(payment_id,counterparty_id,amount,purpose,method) VALUES (?,?,?,?,?)",
            [(payment_id, item.counterparty_id, cents(item.amount), item.purpose, item.method) for item in request.items],
        )
        return self.get_payment_status(PaymentRequest(payment_id=payment_id))

    def get_payment_status(self, request: PaymentRequest):
        row = self.conn.execute(
            """SELECT id,account_id,status,reserve,total,created,reason,validation,total_after FROM payments
               WHERE id=? AND conversation_id=?""", (request.payment_id, self.conversation_id),
        ).fetchone()
        if row is None:
            raise BankError("PAYMENT_NOT_FOUND", "Черновик не найден в этом диалоге.", status=404)
        payment = dict(row)
        payment["validation"] = json.loads(row["validation"]) if row["validation"] else None
        payment["items"] = [dict(item) for item in self.conn.execute(
            """SELECT c.name,c.unp,c.iban,c.category,p.counterparty_id,p.amount,p.purpose,p.method
               FROM payment_items p JOIN counterparties c ON c.id=p.counterparty_id
               WHERE p.payment_id=? ORDER BY p.id""", (request.payment_id,),
        )]
        return PaymentResult.model_validate(payment).model_dump()

    def _verify_amount(self, payment):
        if payment["total"] > ROLE_LIMIT[self.role]:
            raise BankError("ROLE_LIMIT", f"Лимит операции — {display(ROLE_LIMIT[self.role])}.",
                            limit=ROLE_LIMIT[self.role])
        balance = self.get_balance(AccountRequest(account_id=payment["account_id"]))["balance"]
        after = balance - payment["total"]
        if after < payment["reserve"]:
            shortage = payment["reserve"] - after
            if after < 0:
                raise BankError("INSUFFICIENT_FUNDS", f"Для платежа не хватает {display(-after)}.",
                                shortage=-after, balance=balance, reserve=payment["reserve"])
            raise BankError("RESERVE_UNDERRUN", f"Чтобы сохранить заданный остаток, не хватает {display(shortage)}.",
                            shortage=shortage, balance=balance, reserve=payment["reserve"])
        return PaymentValidation(balance_before=balance, balance_after=after).model_dump()

    def validate_payment(self, request: PaymentRequest):
        payment = self.get_payment_status(request)
        if payment["status"] != "draft":
            raise BankError("DRAFT_NOT_PENDING", "Этот черновик больше не ожидает подтверждения.", status=409)
        validation = self._verify_amount(payment)
        self.conn.execute("UPDATE payments SET validation=? WHERE id=?", (json_data(validation), payment["id"]))
        return validation

    def decline_payment(self, request: PaymentRequest):
        payment = self.get_payment_status(request)
        if payment["status"] != "draft":
            raise BankError("DRAFT_NOT_PENDING", "Этот черновик больше не ожидает подтверждения.", status=409)
        self.conn.execute("UPDATE payments SET reason='USER_DECLINED',token_hash=NULL WHERE id=?", (payment["id"],))
        return self.get_payment_status(request)

    def issue_confirmation_token(self, request: PaymentRequest):
        payment = self.get_payment_status(request)
        if payment["status"] != "draft" or not payment["validation"] or payment["reason"]:
            raise BankError("DRAFT_NOT_PENDING", "Этот черновик больше не ожидает подтверждения.", status=409)
        token = secrets.token_urlsafe(32)
        self.conn.execute("UPDATE payments SET token_hash=? WHERE id=?", (digest(token), payment["id"]))
        return token

    def confirm_payment(self, request: ConfirmRequest):
        payment = self.get_payment_status(request)
        row = self.conn.execute("SELECT token_hash FROM payments WHERE id=?", (payment["id"],)).fetchone()
        if payment["status"] != "draft" or not row["token_hash"] or not secrets.compare_digest(row["token_hash"], digest(request.confirmation_token)):
            raise BankError("INVALID_CONFIRMATION", "Нужно актуальное подтверждение операции.", status=409)
        self.conn.execute("UPDATE payments SET token_hash=NULL WHERE id=?", (payment["id"],))
        try:
            validation = self._verify_amount(payment)
            if self.conn.execute(
                """SELECT 1 FROM payment_items p JOIN counterparties c ON c.id=p.counterparty_id
                   WHERE p.payment_id=? AND c.decline=1 LIMIT 1""", (payment["id"],),
            ).fetchone():
                raise BankError("BANK_DECLINED", "Банк отклонил операцию. Списаний нет.", status=409)
        except BankError as error:
            self.conn.execute("UPDATE payments SET status='failed',reason=? WHERE id=?", (error.code, payment["id"]))
            raise
        for item in payment["items"]:
            self.conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", (
                uuid4().hex, payment["account_id"], now(), item["name"], -item["amount"], item["category"],
                item["purpose"], payment["id"],
            ))
        self.conn.execute("UPDATE accounts SET balance=? WHERE id=?", (validation["balance_after"], payment["account_id"]))
        self.conn.execute("UPDATE payments SET status='executed',total_after=? WHERE id=?", (validation["balance_after"], payment["id"]))
        return self.get_payment_status(PaymentRequest(payment_id=payment["id"]))
