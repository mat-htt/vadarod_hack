"""Хранилище mock-банка на SQLite. Суммы хранятся строками, считаются в Decimal.

Одно соединение и один замок на все операции: банк маленький, зато операции атомарны.
"""

import json
import secrets
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ipcore.config import Settings
from ipcore.iban import validate_iban
from ipcore.money import money, to_str
from ipcore.unp import validate_unp

from bank.errors import BankError
from bank.seed import generate

FIRST_PAYMENT_NO = 1841
TAX_REGIMES = ("single", "income", "usn")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS counterparties (
    id TEXT PRIMARY KEY, name TEXT, trade_name TEXT, unp TEXT, iban TEXT,
    kind TEXT, category TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY, ord INTEGER, number TEXT, counterparty_id TEXT, purpose TEXT,
    amount TEXT, issued TEXT, due TEXT, comment TEXT, kind TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS transactions (
    seq INTEGER PRIMARY KEY, id TEXT UNIQUE, date TEXT, direction TEXT, amount TEXT,
    counterparty_id TEXT, category TEXT, purpose TEXT);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, token TEXT, idem_key TEXT UNIQUE, payload TEXT, items TEXT,
    total TEXT, status TEXT, expires_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS erip_services (
    id TEXT PRIMARY KEY, code TEXT, name TEXT, category TEXT, account TEXT, to_pay TEXT, keywords TEXT);
CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY, draft_id TEXT, counterparty_id TEXT, amount TEXT,
    purpose TEXT, invoice_id TEXT, date TEXT);
"""
TABLES = ("meta", "counterparties", "invoices", "transactions", "drafts", "payments", "erip_services")


def display(name: str, trade_name: str) -> str:
    return f"{name} «{trade_name}»" if trade_name else name


def parse_amount(value) -> Decimal:
    """Сумма из запроса: строка или целое, больше нуля, не больше двух знаков после запятой."""
    if isinstance(value, float) or isinstance(value, bool):
        raise BankError("INVALID_AMOUNT", "Сумма передаётся строкой, например \"1500.00\"")
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation:
        raise BankError("INVALID_AMOUNT", f"Не сумма: {value!r}") from None
    if not amount.is_finite() or amount.as_tuple().exponent < -2:
        raise BankError("INVALID_AMOUNT", f"Сумма должна быть с точностью до копейки: {value}")
    if amount <= 0:
        raise BankError("INVALID_AMOUNT", "Сумма платежа должна быть больше нуля")
    return money(amount)


class Bank:
    def __init__(self, db_path: Path | str, settings: Settings):
        self.settings = settings
        self.fail_next: str | None = None
        self._lock = threading.RLock()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            if self._meta("balance") is None:
                self.reset()

    # --- служебное --------------------------------------------------------------

    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        return self._db.execute(sql, args).fetchall()

    def _meta(self, key: str) -> str | None:
        row = self._q("SELECT value FROM meta WHERE key = ?", (key,))
        return row[0]["value"] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))

    @property
    def today(self) -> str:
        return self.settings.today.isoformat()

    def reset(self) -> None:
        """Вернуть демо-данные к исходным."""
        data = generate(self.settings.seed)
        with self._lock:
            self._db.execute("BEGIN")
            for table in TABLES:
                self._db.execute(f"DELETE FROM {table}")
            p = data.profile
            for key, value in {
                "name": p.name, "unp": p.unp, "iban": p.iban, "currency": p.currency,
                "tax_regime": p.tax_regime, "balance": to_str(data.balance),
                "next_payment_no": str(FIRST_PAYMENT_NO),
            }.items():
                self._set_meta(key, value)
            self._db.executemany(
                "INSERT INTO counterparties VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(c.id, c.name, c.trade_name, c.unp, c.iban, c.kind, c.category, c.note)
                 for c in data.counterparties])
            self._db.executemany(
                "INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(i.id, n, i.number, i.counterparty_id, i.purpose, to_str(i.amount),
                  i.issued.isoformat(), i.due.isoformat(), i.comment, i.kind, i.status)
                 for n, i in enumerate(data.invoices)])
            self._db.executemany(
                "INSERT INTO erip_services VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(e.id, e.code, e.name, e.category, e.account, to_str(e.to_pay), e.keywords)
                 for e in data.erip_services])
            self._db.executemany(
                "INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(n, t.id, t.date.isoformat(), t.direction, to_str(t.amount), t.counterparty_id,
                  t.category, t.purpose) for n, t in enumerate(data.transactions, start=1)])
            self._db.execute("COMMIT")
            self.fail_next = None

    # --- счёт -------------------------------------------------------------------

    def balance(self) -> Decimal:
        return money(self._meta("balance"))

    def account(self) -> dict:
        with self._lock:
            return {
                "name": self._meta("name"), "unp": self._meta("unp"), "iban": self._meta("iban"),
                "tax_regime": self._meta("tax_regime"), "currency": self._meta("currency"),
                "balance": to_str(self.balance()),
                "daily_limit": to_str(self.settings.daily_limit),
                "spent_today": to_str(self._daily_spent()),
            }

    def set_tax_regime(self, regime: str) -> dict:
        if regime not in TAX_REGIMES:
            raise BankError("INVALID_REQUEST", f"Налоговый режим: {', '.join(TAX_REGIMES)}")
        with self._lock:
            self._set_meta("tax_regime", regime)
        return self.account()

    # --- справочники и выписка --------------------------------------------------

    @staticmethod
    def _cp_json(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "name": row["name"], "trade_name": row["trade_name"],
            "display": display(row["name"], row["trade_name"]), "unp": row["unp"], "iban": row["iban"],
            "kind": row["kind"], "category": row["category"], "note": row["note"],
        }

    def counterparties(self, q: str | None = None) -> list[dict]:
        with self._lock:
            rows = self._q("SELECT * FROM counterparties ORDER BY id")
        items = [self._cp_json(r) for r in rows]
        if q:
            needle = q.strip().casefold().replace("ё", "е")
            items = [c for c in items if needle in
                     f"{c['name']} {c['trade_name']} {c['unp']}".casefold().replace("ё", "е")]
        return items

    def counterparty(self, cp_id: str) -> dict:
        with self._lock:
            rows = self._q("SELECT * FROM counterparties WHERE id = ?", (cp_id,))
        if not rows:
            raise BankError("NOT_FOUND", f"Контрагент {cp_id} не найден")
        return self._cp_json(rows[0])

    def transactions(self, date_from=None, date_to=None, direction=None,
                     counterparty_id=None, category=None) -> list[dict]:
        sql = ("SELECT t.*, c.name AS cp_name, c.trade_name AS cp_trade FROM transactions t "
               "LEFT JOIN counterparties c ON c.id = t.counterparty_id WHERE 1=1")
        args: list = []
        for clause, value in (("t.date >= ?", date_from), ("t.date <= ?", date_to),
                              ("t.direction = ?", direction), ("t.counterparty_id = ?", counterparty_id),
                              ("t.category = ?", category)):
            if value:
                sql += f" AND {clause}"
                args.append(value)
        with self._lock:
            rows = self._q(sql + " ORDER BY t.seq", args)
        return [{
            "id": r["id"], "date": r["date"], "direction": r["direction"], "amount": r["amount"],
            "counterparty_id": r["counterparty_id"],
            "counterparty": display(r["cp_name"], r["cp_trade"]) if r["cp_name"] else None,
            "category": r["category"], "purpose": r["purpose"],
        } for r in rows]

    def invoices(self, status: str | None = "unpaid") -> list[dict]:
        sql = ("SELECT i.*, c.name AS cp_name, c.trade_name AS cp_trade FROM invoices i "
               "JOIN counterparties c ON c.id = i.counterparty_id")
        args: list = []
        if status and status != "all":
            sql += " WHERE i.status = ?"
            args.append(status)
        with self._lock:
            rows = self._q(sql + " ORDER BY i.ord", args)
        return [{
            "id": r["id"], "number": r["number"], "counterparty_id": r["counterparty_id"],
            "counterparty": display(r["cp_name"], r["cp_trade"]), "purpose": r["purpose"],
            "amount": r["amount"], "issued": r["issued"], "due": r["due"], "comment": r["comment"],
            "kind": r["kind"], "status": r["status"],
        } for r in rows]

    # --- ЕРИП -------------------------------------------------------------------

    @staticmethod
    def _erip_json(row: sqlite3.Row) -> dict:
        return {"id": row["id"], "code": row["code"], "name": row["name"], "display": f"ЕРИП · {row['name']}",
                "category": row["category"], "account": row["account"], "to_pay": row["to_pay"]}

    def erip_services(self, q: str | None = None) -> list[dict]:
        with self._lock:
            rows = self._q("SELECT * FROM erip_services ORDER BY id")
        items = [(self._erip_json(r), f"{r['name']} {r['code']} {r['keywords']}".casefold()) for r in rows]
        if q:
            # грубая замена морфологии: «коммуналку» находит «коммуналка» по первым 5 буквам
            words = [w[:5] for w in q.casefold().replace("ё", "е").split() if len(w) >= 3]
            scored = [(sum(w in hay for w in words), e) for e, hay in items]
            best = max((score for score, _ in scored), default=0)
            # оставляем только лучшие совпадения: «коммуналку офиса» — не «электроэнергия офиса»
            return [e for score, e in scored if best and score == best]
        return [e for e, _ in items]

    def erip_service(self, service_id: str) -> dict:
        with self._lock:
            rows = self._q("SELECT * FROM erip_services WHERE id = ?", (service_id,))
        if not rows:
            raise BankError("NOT_FOUND", f"Услуга ЕРИП {service_id} не найдена")
        return self._erip_json(rows[0])

    # --- платежи ----------------------------------------------------------------

    def _daily_spent(self) -> Decimal:
        rows = self._q("SELECT amount FROM payments WHERE date = ?", (self.today,))
        return money(sum((Decimal(r["amount"]) for r in rows), Decimal("0")))

    def _check_funds(self, total: Decimal) -> None:
        balance = self.balance()
        if total > balance:
            raise BankError("INSUFFICIENT_FUNDS",
                            f"Не хватает средств: нужно {to_str(total)}, на счёте {to_str(balance)}")
        limit = self.settings.daily_limit
        spent = self._daily_spent()
        if spent + total > limit:
            raise BankError("DAILY_LIMIT_EXCEEDED",
                            f"Превышен дневной лимит {to_str(limit)}: сегодня уже {to_str(spent)}")

    def _validate_items(self, items: list[dict]) -> list[dict]:
        if not items:
            raise BankError("INVALID_REQUEST", "В черновике нет платежей")
        seen_invoices: set[str] = set()
        checked = []
        for item in items:
            amount = parse_amount(item.get("amount"))
            if item.get("erip_service_id"):
                svc = self.erip_service(item["erip_service_id"])
                checked.append({
                    "counterparty_id": None, "erip_service_id": svc["id"], "counterparty": svc["display"],
                    "iban": None, "account": svc["account"], "amount": to_str(amount),
                    "purpose": (item.get("purpose") or f"Оплата: {svc['name']}").strip()[:200],
                    "invoice_id": None, "invoice_number": None, "category": svc["category"],
                })
                continue
            cp = self.counterparty(item.get("counterparty_id") or "")
            if (err := validate_unp(cp["unp"])):
                raise BankError("INVALID_UNP", f"{cp['display']}: {err}")
            if (err := validate_iban(cp["iban"])):
                raise BankError("INVALID_IBAN", f"{cp['display']}: {err}")
            invoice_id = item.get("invoice_id")
            number = None
            if invoice_id:
                rows = self._q("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
                if not rows or rows[0]["counterparty_id"] != cp["id"]:
                    raise BankError("NOT_FOUND", f"Счёт {invoice_id} не найден у {cp['display']}")
                inv = rows[0]
                if inv["status"] != "unpaid" or invoice_id in seen_invoices:
                    raise BankError("DUPLICATE_PAYMENT", f"Счёт {inv['number']} уже оплачен")
                if money(inv["amount"]) != amount:
                    raise BankError("INVALID_AMOUNT",
                                    f"Сумма {to_str(amount)} не совпадает со счётом {inv['number']} "
                                    f"({inv['amount']})")
                seen_invoices.add(invoice_id)
                number = inv["number"]
            checked.append({
                "counterparty_id": cp["id"], "counterparty": cp["display"], "iban": cp["iban"],
                "amount": to_str(amount), "purpose": (item.get("purpose") or "").strip()[:200],
                "invoice_id": invoice_id, "invoice_number": number,
            })
        return checked

    def _draft_json(self, row: sqlite3.Row) -> dict:
        total = money(row["total"])
        return {
            "draft_id": row["id"], "token": row["token"], "status": row["status"],
            "expires_at": row["expires_at"], "items": json.loads(row["items"]),
            "total": to_str(total), "balance_after": to_str(self.balance() - total),
        }

    def prepare(self, items: list[dict], idempotency_key: str) -> dict:
        if not idempotency_key:
            raise BankError("INVALID_REQUEST", "Нужен idempotency_key")
        with self._lock:
            checked_payload = None
            existing = self._q("SELECT * FROM drafts WHERE idem_key = ?", (idempotency_key,))
            if existing:
                payload = json.dumps(_canonical(items), ensure_ascii=False, sort_keys=True)
                if existing[0]["payload"] != payload:
                    raise BankError("DUPLICATE_PAYMENT",
                                    "Этот ключ идемпотентности уже использован для другого платежа")
                return self._draft_json(existing[0])

            checked = self._validate_items(items)
            total = money(sum((Decimal(i["amount"]) for i in checked), Decimal("0")))
            self._check_funds(total)
            now = datetime.now(UTC)
            expires = now + timedelta(seconds=self.settings.token_ttl_seconds)
            draft_id = f"d_{secrets.token_hex(4)}"
            checked_payload = json.dumps(_canonical(items), ensure_ascii=False, sort_keys=True)
            self._db.execute(
                "INSERT INTO drafts VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
                (draft_id, secrets.token_urlsafe(16), idempotency_key, checked_payload,
                 json.dumps(checked, ensure_ascii=False), to_str(total),
                 expires.isoformat(), now.isoformat()))
            return self._draft_json(self._q("SELECT * FROM drafts WHERE id = ?", (draft_id,))[0])

    def confirm(self, draft_id: str, token: str) -> dict:
        with self._lock:
            rows = self._q("SELECT * FROM drafts WHERE id = ?", (draft_id,))
            if not rows or rows[0]["status"] != "pending" or not secrets.compare_digest(
                    rows[0]["token"], token or ""):
                raise BankError("TOKEN_INVALID", "Токен подтверждения недействителен или уже использован")
            draft = rows[0]
            if datetime.fromisoformat(draft["expires_at"]) <= datetime.now(UTC):
                self._db.execute("UPDATE drafts SET status = 'expired' WHERE id = ?", (draft_id,))
                raise BankError("TOKEN_EXPIRED", "Время на подтверждение истекло, подготовьте платёж заново")

            items = json.loads(draft["items"])
            total = money(draft["total"])
            for item in items:
                if item["invoice_id"]:
                    status = self._q("SELECT status FROM invoices WHERE id = ?", (item["invoice_id"],))
                    if status[0]["status"] != "unpaid":
                        raise BankError("DUPLICATE_PAYMENT", f"Счёт {item['invoice_number']} уже оплачен")
            self._check_funds(total)

            self._db.execute("BEGIN")
            try:
                next_no = int(self._meta("next_payment_no"))
                seq = self._q("SELECT COALESCE(MAX(seq), 0) AS m FROM transactions")[0]["m"]
                payment_ids = []
                for item in items:
                    pid = str(next_no)
                    next_no += 1
                    seq += 1
                    payment_ids.append(pid)
                    erip_id = item.get("erip_service_id")
                    self._db.execute("INSERT INTO payments VALUES (?, ?, ?, ?, ?, ?, ?)",
                                     (pid, draft_id, item["counterparty_id"] or erip_id, item["amount"],
                                      item["purpose"], item["invoice_id"], self.today))
                    if erip_id:
                        category = item["category"]
                        purpose = f"ЕРИП: {item['counterparty'].removeprefix('ЕРИП · ')}, {item['account']}"
                        self._db.execute("UPDATE erip_services SET to_pay = '0.00' WHERE id = ?", (erip_id,))
                    else:
                        category = self._q("SELECT category FROM counterparties WHERE id = ?",
                                           (item["counterparty_id"],))[0]["category"]
                        purpose = item["purpose"]
                    self._db.execute("INSERT INTO transactions VALUES (?, ?, ?, 'out', ?, ?, ?, ?)",
                                     (seq, f"t_{seq:04d}", self.today, item["amount"],
                                      item["counterparty_id"], category, purpose))
                    if item["invoice_id"]:
                        self._db.execute("UPDATE invoices SET status = 'paid' WHERE id = ?",
                                         (item["invoice_id"],))
                new_balance = self.balance() - total
                self._set_meta("balance", to_str(new_balance))
                self._set_meta("next_payment_no", str(next_no))
                self._db.execute("UPDATE drafts SET status = 'done' WHERE id = ?", (draft_id,))
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            return {"status": "done", "payment_ids": payment_ids, "total": to_str(total),
                    "balance": to_str(new_balance)}


def _canonical(items: list[dict]) -> list[dict]:
    """Запрос в сравнимом виде для проверки идемпотентности."""
    out = []
    for i in items:
        try:
            amount = to_str(Decimal(str(i.get("amount"))))
        except (InvalidOperation, ValueError):
            amount = str(i.get("amount"))
        out.append({"counterparty_id": i.get("counterparty_id"), "erip_service_id": i.get("erip_service_id"),
                    "amount": amount,
                    "purpose": (i.get("purpose") or "").strip(), "invoice_id": i.get("invoice_id")})
    return out
