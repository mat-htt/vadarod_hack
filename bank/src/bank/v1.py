"""Банк по спецификации организаторов: /api/v1/clients, accounts, counterparties, documents.

Жизненный цикл документа (по лекции «Путешествие электронного документа»):
  Черновик 17000 → Готов к подписанию 17010 → (подпись) Принят банком 17020 → Исполнен 17041
                                                                         ↘ Отклонен 17060
  Отозван 17070 — клиент отозвал до исполнения.
Принят ≠ исполнен: после подписи сумма резервируется, исполнение — отдельный шаг АБС через abs_delay секунд.
Подписывается хеш нормализованного документа; любое изменение после выдачи кода подтверждения
меняет версию и хеш, и старый код перестаёт действовать.

Расширения команды (нет в спецификации, помечены в OpenAPI тегом «расширение»):
  GET  /documents/{id}, POST /documents/{id}/confirmation, POST /documents/{id}/revoke,
  GET  /accounts/{iban}/statement, правила регулярных платежей, служебные /admin/*.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import unicodedata
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from ipcore.iban import validate_iban
from ipcore.money import money, to_str

from bank.dataset import STATUSES, Dataset, attrs, build, status_obj

MINSK = timezone(timedelta(hours=3))

SCHEMA = """
CREATE TABLE IF NOT EXISTS v1_clients (id INTEGER PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v1_accounts (iban TEXT PRIMARY KEY, client_id INTEGER, code TEXT, alpha TEXT, balance TEXT);
CREATE TABLE IF NOT EXISTS v1_counterparties (client_id INTEGER, cp_id TEXT, body TEXT, PRIMARY KEY (client_id, cp_id));
CREATE TABLE IF NOT EXISTS v1_documents (
    id INTEGER PRIMARY KEY, client_id INTEGER, doc_type TEXT, attributes TEXT, status_id INTEGER,
    status_desc TEXT, is_favorite INTEGER, creator INTEGER, post_creator INTEGER, service_type TEXT,
    origin TEXT, stage TEXT, hold INTEGER, version INTEGER, counterparty_id TEXT,
    created_at TEXT, updated_at TEXT, execute_at TEXT, signed_by TEXT, rule_id TEXT);
CREATE TABLE IF NOT EXISTS v1_idem (key TEXT PRIMARY KEY, scope TEXT, request_hash TEXT, status INTEGER, response TEXT);
CREATE TABLE IF NOT EXISTS v1_statement (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, account TEXT, date TEXT, direction TEXT,
    amount TEXT, counterparty TEXT, unp TEXT, purpose TEXT, doc_id INTEGER, origin TEXT);
CREATE TABLE IF NOT EXISTS v1_rules (
    id TEXT PRIMARY KEY, client_id INTEGER, counterparty_id TEXT, account TEXT, amount TEXT, purpose TEXT,
    interval TEXT, next_date TEXT, anchor_day INTEGER, state TEXT, origin TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS v1_rule_dependencies (rule_id TEXT PRIMARY KEY, parent TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v1_rule_runs (rule_id TEXT, scheduled_date TEXT, doc_id INTEGER, PRIMARY KEY (rule_id, scheduled_date));
CREATE TABLE IF NOT EXISTS v1_challenges (
    doc_id INTEGER, version INTEGER, doc_hash TEXT, code_hash TEXT, session TEXT, expires_at TEXT, used INTEGER,
    PRIMARY KEY (doc_id, version));
CREATE TABLE IF NOT EXISTS v1_audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, request_id TEXT, client_id INTEGER, action TEXT,
    entity TEXT, result TEXT, detail TEXT, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS v1_meta (key TEXT PRIMARY KEY, value TEXT);
"""
TABLES = ("v1_clients", "v1_accounts", "v1_counterparties", "v1_documents", "v1_idem", "v1_statement",
          "v1_rules", "v1_rule_dependencies", "v1_rule_runs", "v1_challenges", "v1_audit", "v1_meta")

REQUIRED = {
    "COMMON_COLUMNS_CUSTOMER_ACCOUNT": "счёт списания", "COMMON_COLUMNS_AMOUNT": "сумма",
    "PAYMENT_PURPOSE": "назначение", "COMMON_COLUMNS_CONTRAGENT": "получатель",
    "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": "УНП получателя",
    "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": "счёт получателя", "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": "БИК банка получателя",
}
EDITABLE = {"PAYMENT_TYPE", "PAYMENT_URGENCY", "CHARGES_TYPE", "COMMON_COLUMNS_DOC_DATE", "COMMON_COLUMNS_DOC_NUMBER",
            "COMMON_COLUMNS_CUSTOMER_ACCOUNT", "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE", "COMMON_COLUMNS_AMOUNT",
            "PAYMENT_PURPOSE", "COMMON_COLUMNS_CONTRAGENT", "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER",
            "COMMON_COLUMNS_CONTRAGENT_ACCOUNT", "CONTRAGENT_BANK_NAME", "COMMON_COLUMNS_CONTRAGENT_BANK_BIC",
            "COMMON_COLUMNS_CONTRAGENT_BANK_COUNTRY_CODE"}
FINAL = {17020, 17041, 17060, 17070}
_INVISIBLE = {"​", "‌", "‍", "﻿", "­"}


class V1Error(Exception):
    """Ошибка в формате спецификации: {timestamp, status, error, message, path} + code для агента."""

    REASONS = {400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 409: "Conflict",
               422: "Unprocessable Entity", 500: "Internal Server Error", 502: "Bad Gateway", 504: "Gateway Timeout"}

    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra

    def body(self, path: str, request_id: str | None) -> dict:
        return {"timestamp": now().isoformat(timespec="seconds"), "status": self.status,
                "error": self.REASONS.get(self.status, "Error"), "message": self.message, "path": path,
                "requestId": request_id, "code": self.code, **self.extra}


def now() -> datetime:
    return datetime.now(MINSK)


def ru_dt(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y %H:%M:%S")


def parse_ru_date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], "%d.%m.%Y").date()
    except ValueError:
        return None


def normalize_value(value: str | None) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    return "".join(ch for ch in text if ch not in _INVISIBLE).strip()


def document_hash(attributes: list[dict]) -> str:
    """Хеш нормализованного документа: поля отсортированы, NFC, без невидимых символов."""
    pairs = sorted((a["enumName"], normalize_value(a["value"])) for a in attributes
                   if a["enumName"] not in {"COMMON_COLUMNS_DATE_RECEIVED", "COMMON_COLUMNS_DATE_EXECUTION",
                                            "COMMON_COLUMNS_DOC_REFERENCE"})
    return hashlib.sha256(json.dumps(pairs, ensure_ascii=False).encode()).hexdigest()


def parse_money(value: str | None, field: str = "COMMON_COLUMNS_AMOUNT") -> Decimal:
    try:
        amount = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, AttributeError):
        raise V1Error(422, "INVALID_AMOUNT", f"{field}: не сумма ({value!r})") from None
    if not amount.is_finite() or amount.as_tuple().exponent < -2:
        raise V1Error(422, "INVALID_AMOUNT", "Сумма должна быть с точностью до копейки")
    if amount <= 0:
        raise V1Error(422, "INVALID_AMOUNT", "Сумма платежа должна быть больше нуля")
    return money(amount)


class V1Bank:
    def __init__(self, db: sqlite3.Connection, lock: threading.RLock, settings, strict_checksums: bool = False):
        self.db, self.lock, self.settings = db, lock, settings
        self.abs_delay = int(getattr(settings, "abs_delay_seconds", 6))
        self.challenge_ttl = int(getattr(settings, "token_ttl_seconds", 600))
        self.fail_next: dict | None = None
        self.ai_stopped = False
        with self.lock:
            self.db.executescript(SCHEMA)
            if not self._q("SELECT 1 FROM v1_clients LIMIT 1"):
                self.reset()

    # --- служебное --------------------------------------------------------------------
    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def reset(self, dataset: Dataset | None = None) -> None:
        ds = dataset or build(supplement_path=None)
        with self.lock:
            self.db.execute("BEGIN")
            for t in TABLES:
                self.db.execute(f"DELETE FROM {t}")
            self.db.execute("DELETE FROM sqlite_sequence WHERE name IN ('v1_statement','v1_audit')")
            for c in ds.clients:
                self.db.execute("INSERT INTO v1_clients VALUES (?, ?)", (c["id"], json.dumps(c, ensure_ascii=False)))
            for a in ds.accounts:
                self.db.execute("INSERT INTO v1_accounts VALUES (?, ?, ?, ?, ?)",
                                (a["accountNumber"], a["clientId"], a["currency"]["code"], a["currency"]["alphaCode"],
                                 a["balance"]))
            for cid, cps in ds.counterparties.items():
                for cp in cps:
                    self.db.execute("INSERT INTO v1_counterparties VALUES (?, ?, ?)",
                                    (int(cid), cp["counterparty_id"], json.dumps(cp, ensure_ascii=False)))
            ts = now().isoformat()
            for d in ds.documents:
                self.db.execute(
                    "INSERT INTO v1_documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (d["id"], d["clientId"], d["docType"], json.dumps(d["attributes"], ensure_ascii=False),
                     d["status"]["id"], d["status"].get("businessDescription"), int(d.get("isFavorite", False)),
                     d.get("customerCreatorId"), d.get("postClientCreatorId"), d.get("serviceType", "MOBILE_CLIENT"),
                     d.get("origin", "organizer"), d.get("stage"), int(d.get("hold", False)), 1, d.get("counterpartyId"),
                     ts, ts, None, None, None))
                a = attrs(d)
                if d["status"]["id"] == 17041:
                    when = parse_ru_date(a.get("COMMON_COLUMNS_DOC_DATE"))
                    self._statement(d["clientId"], a["COMMON_COLUMNS_CUSTOMER_ACCOUNT"], when, "out",
                                    a["COMMON_COLUMNS_AMOUNT"], a.get("COMMON_COLUMNS_CONTRAGENT"),
                                    a.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"), a.get("PAYMENT_PURPOSE"),
                                    d["id"], d.get("origin", "organizer"))
            sup = getattr(ds, "supplement", {}) or {}
            clients = {c["id"]: c for c in ds.clients}
            for line in sup.get("statement", []):
                c = clients[line["clientId"]]
                self._statement(c["id"], c["accounts"][line.get("accountIndex", 0)], date.fromisoformat(line["date"]),
                                "in", line["amount"], line["payer"], None, line["purpose"], None, "team")
            for r in sup.get("rules", []):
                c = clients[r["clientId"]]
                nd = date.fromisoformat(r["next_date"])
                self.db.execute("INSERT INTO v1_rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                (r["id"], c["id"], r["counterpartyId"], c["accounts"][r.get("accountIndex", 0)],
                                 r["amount"], r["purpose"], r["interval"], nd.isoformat(), nd.day, r["state"], "team", ts))
            self.db.execute("INSERT INTO v1_meta VALUES ('next_doc_id', '20095400')")
            self.db.execute("INSERT INTO v1_meta VALUES ('next_doc_number', '2026200')")
            self.db.execute("COMMIT")
            self.fail_next = None
            self.ai_stopped = False

    def _statement(self, client_id, account, when: date | None, direction, amount, cp, unp, purpose, doc_id, origin):
        self.db.execute("INSERT INTO v1_statement (client_id, account, date, direction, amount, counterparty, unp, "
                        "purpose, doc_id, origin) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (client_id, account, when.isoformat() if when else None, direction, to_str(amount), cp, unp,
                         purpose, doc_id, origin))

    def _next(self, key: str) -> int:
        value = int(self._q("SELECT value FROM v1_meta WHERE key = ?", (key,))[0]["value"])
        self.db.execute("UPDATE v1_meta SET value = ? WHERE key = ?", (str(value + 1), key))
        return value

    def audit(self, request_id: str | None, client_id: int | None, action: str, entity: str, result: str,
              detail: dict | None = None) -> None:
        """Банковский журнал: только дописывается, каждая запись содержит хеш предыдущей."""
        prev = self._q("SELECT hash FROM v1_audit ORDER BY seq DESC LIMIT 1")
        prev_hash = prev[0]["hash"] if prev else "0" * 64
        ts = now().isoformat(timespec="seconds")
        body = json.dumps([ts, request_id, client_id, action, entity, result, detail or {}], ensure_ascii=False)
        digest = hashlib.sha256((prev_hash + body).encode()).hexdigest()
        self.db.execute("INSERT INTO v1_audit (ts, request_id, client_id, action, entity, result, detail, prev_hash, hash)"
                        " VALUES (?,?,?,?,?,?,?,?,?)",
                        (ts, request_id, client_id, action, entity, result, json.dumps(detail or {}, ensure_ascii=False),
                         prev_hash, digest))

    def audit_rows(self, client_id: int | None = None, limit: int = 500) -> list[dict]:
        sql, args = "SELECT * FROM v1_audit", []
        if client_id:
            sql += " WHERE client_id = ?"
            args.append(client_id)
        rows = self._q(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit))
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]

    def verify_audit_chain(self) -> bool:
        prev = "0" * 64
        for r in self._q("SELECT * FROM v1_audit ORDER BY seq"):
            body = json.dumps([r["ts"], r["request_id"], r["client_id"], r["action"], r["entity"], r["result"],
                               json.loads(r["detail"])], ensure_ascii=False)
            if r["prev_hash"] != prev or hashlib.sha256((prev + body).encode()).hexdigest() != r["hash"]:
                return False
            prev = r["hash"]
        return True

    # --- АБС: исполнение принятых документов и запуск правил ----------------------------
    def tick(self) -> None:
        """Ленивое «время АБС»: на каждом запросе исполняем созревшие документы и правила."""
        with self.lock:
            ts = now()
            due = self._q("SELECT * FROM v1_documents WHERE status_id = 17020 AND hold = 0 AND execute_at IS NOT NULL "
                          "AND execute_at <= ?", (ts.isoformat(),))
            for row in due:
                self._execute(row, ts)
            if not self.ai_stopped:
                self._run_rules(ts.date())

    def _execute(self, row: sqlite3.Row, ts: datetime) -> None:
        attributes = json.loads(row["attributes"])
        a = {x["enumName"]: x["value"] for x in attributes}
        amount = money(a["COMMON_COLUMNS_AMOUNT"])
        acc = self._q("SELECT * FROM v1_accounts WHERE iban = ?", (a["COMMON_COLUMNS_CUSTOMER_ACCOUNT"],))[0]
        self.db.execute("BEGIN")
        try:
            balance = money(acc["balance"])
            if balance < amount:
                self._set_status(row["id"], 17060, "Отклонён АБС: на счёте недостаточно средств на момент исполнения. "
                                                   "Деньги не списывались.", attributes)
                self.audit(None, row["client_id"], "abs.reject", f"document:{row['id']}", "rejected",
                           {"reason": "INSUFFICIENT_FUNDS", "amount": to_str(amount)})
            else:
                self.db.execute("UPDATE v1_accounts SET balance = ? WHERE iban = ?", (to_str(balance - amount), acc["iban"]))
                _set(attributes, "COMMON_COLUMNS_DATE_EXECUTION", ru_dt(ts))
                _set(attributes, "COMMON_COLUMNS_DOC_REFERENCE", f"IFT{row['id']:013d}")
                self.db.execute("UPDATE v1_documents SET attributes = ?, status_id = 17041, status_desc = NULL, stage = "
                                "'executed', updated_at = ? WHERE id = ?",
                                (json.dumps(attributes, ensure_ascii=False), ts.isoformat(), row["id"]))
                self._statement(row["client_id"], acc["iban"], ts.date(), "out", amount, a.get("COMMON_COLUMNS_CONTRAGENT"),
                                a.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"), a.get("PAYMENT_PURPOSE"),
                                row["id"], row["origin"])
                self.audit(None, row["client_id"], "abs.execute", f"document:{row['id']}", "executed",
                           {"amount": to_str(amount), "account": _mask(acc["iban"]),
                            "balance_after": to_str(balance - amount)})
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def _run_rules(self, today: date) -> None:
        rules = self._q("SELECT * FROM v1_rules WHERE state = 'active' AND next_date <= ?", (today.isoformat(),))
        for rule in rules:
            scheduled = date.fromisoformat(rule["next_date"])
            if self._q("SELECT 1 FROM v1_rule_runs WHERE rule_id = ? AND scheduled_date = ?", (rule["id"], rule["next_date"])):
                continue
            dependency = self._q("SELECT parent FROM v1_rule_dependencies WHERE rule_id = ?", (rule["id"],))
            if dependency and not self._q(
                "SELECT 1 FROM v1_rule_runs r JOIN v1_documents d ON d.id=r.doc_id "
                "WHERE r.rule_id=? AND r.scheduled_date=? AND d.status_id=17041",
                (dependency[0]["parent"], rule["next_date"])
            ):
                continue
            cp = self.counterparty(rule["client_id"], rule["counterparty_id"])
            doc_id = self._new_document(rule["client_id"], "INTERNET_CLIENT", 30700047, origin="rule", rule_id=rule["id"])
            fields = _payment_fields(cp, rule["account"], rule["amount"], rule["purpose"])
            self._patch(rule["client_id"], doc_id, fields, None, request_id=None)
            self.db.execute("INSERT INTO v1_rule_runs VALUES (?, ?, ?)", (rule["id"], rule["next_date"], doc_id))
            nxt = next_occurrence(scheduled, rule["interval"], rule["anchor_day"], today)
            self.db.execute("UPDATE v1_rules SET next_date = ? WHERE id = ?", (nxt.isoformat(), rule["id"]))
            self.audit(None, rule["client_id"], "rule.draft", f"rule:{rule['id']}", "draft_created",
                       {"document": doc_id, "scheduled": rule["next_date"]})

    # --- чтение -----------------------------------------------------------------------
    def client(self, client_id: int) -> dict:
        rows = self._q("SELECT body FROM v1_clients WHERE id = ?", (client_id,))
        if not rows:
            raise V1Error(404, "CLIENT_NOT_FOUND", f"Клиент с id={client_id} не найден")
        return {"Id": client_id, **json.loads(rows[0]["body"])}

    def clients(self) -> list[dict]:
        return [self.client(r["id"]) for r in self._q("SELECT id FROM v1_clients ORDER BY id")]

    def balance(self, iban: str, client_id: int | None) -> dict:
        if (err := validate_iban(iban)) and len(iban.replace(" ", "")) != 28:
            raise V1Error(400, "INVALID_IBAN", f"Некорректный формат IBAN: {err}")
        rows = self._q("SELECT * FROM v1_accounts WHERE iban = ?", (iban,))
        if not rows:
            if err:
                raise V1Error(400, "INVALID_IBAN", f"Некорректный IBAN: {err}")
            raise V1Error(404, "ACCOUNT_NOT_FOUND", f"Счет {iban} не найден")
        acc = rows[0]
        if client_id is not None and acc["client_id"] != client_id:
            raise V1Error(403, "FORBIDDEN", "Счёт принадлежит другому клиенту")
        reserved = self.reserved(iban)
        ledger = money(acc["balance"])
        return {"accountNumber": iban, "clientId": acc["client_id"],
                "currency": {"code": acc["code"], "alphaCode": acc["alpha"]},
                "balance": to_str(ledger - reserved), "ledgerBalance": to_str(ledger), "reserved": to_str(reserved)}

    def reserved(self, iban: str) -> Decimal:
        total = Decimal("0")
        for row in self._q("SELECT attributes FROM v1_documents WHERE status_id = 17020"):
            a = {x["enumName"]: x["value"] for x in json.loads(row["attributes"])}
            if a.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") == iban:
                total += money(a["COMMON_COLUMNS_AMOUNT"])
        return money(total)

    def counterparties(self, client_id: int, unp: str | None = None, name: str | None = None) -> list[dict]:
        self.client(client_id)
        items = [json.loads(r["body"]) for r in
                 self._q("SELECT body FROM v1_counterparties WHERE client_id = ? ORDER BY cp_id", (client_id,))]
        if unp:
            items = [c for c in items if c["unp"] == unp.strip()]
        if name:
            needle = name.strip().casefold().replace("ё", "е")
            items = [c for c in items if needle in c["name"].casefold().replace("ё", "е")]
        return items

    def counterparty(self, client_id: int, cp_id: str) -> dict:
        rows = self._q("SELECT body FROM v1_counterparties WHERE client_id = ? AND cp_id = ?", (client_id, cp_id))
        if not rows:
            raise V1Error(404, "COUNTERPARTY_NOT_FOUND", f"Контрагент {cp_id} не найден у клиента {client_id}")
        return json.loads(rows[0]["body"])

    def _doc_json(self, row: sqlite3.Row) -> dict:
        attributes = json.loads(row["attributes"])
        return {
            "id": row["id"], "docType": row["doc_type"], "attributes": attributes,
            "status": status_obj(row["status_id"], row["status_desc"]),
            "customerCreatorId": row["creator"], "postClientCreatorId": row["post_creator"],
            "serviceType": row["service_type"], "isFavorite": bool(row["is_favorite"]),
            # расширение команды: для объяснимости и восстановления после перезагрузки
            "version": row["version"], "documentHash": document_hash(attributes), "origin": row["origin"],
            "stage": row["stage"], "counterpartyId": row["counterparty_id"], "ruleId": row["rule_id"],
            "executeAt": row["execute_at"], "updatedAt": row["updated_at"],
        }

    def documents(self, client_id: int, doc_type=None, status_id=None, date_from=None, date_to=None, is_favorite=None,
                  limit: int = 20, offset: int = 0, counterparty_id=None, q=None, amount=None, account=None) -> list[dict]:
        self.client(client_id)
        if limit < 1 or limit > 100 or offset < 0:
            raise V1Error(400, "INVALID_REQUEST", "limit должен быть от 1 до 100, offset ≥ 0")
        try:
            dfrom = date.fromisoformat(date_from) if date_from else None
            dto = date.fromisoformat(date_to) if date_to else None
        except ValueError:
            raise V1Error(400, "INVALID_REQUEST", "Даты фильтра в формате YYYY-MM-DD") from None
        rows = self._q("SELECT * FROM v1_documents WHERE client_id = ? ORDER BY id DESC", (client_id,))
        out = []
        for row in rows:
            d = self._doc_json(row)
            a = {x["enumName"]: x["value"] for x in d["attributes"]}
            when = parse_ru_date(a.get("COMMON_COLUMNS_DOC_DATE"))
            if doc_type and d["docType"] != doc_type:
                continue
            if status_id is not None and d["status"]["id"] != status_id:
                continue
            if is_favorite is not None and d["isFavorite"] != is_favorite:
                continue
            if dfrom and (not when or when < dfrom) or dto and (not when or when > dto):
                continue
            if counterparty_id and d["counterpartyId"] != counterparty_id:
                continue
            if account and a.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT") != account:
                continue
            if amount and money(a.get("COMMON_COLUMNS_AMOUNT") or "0") != money(amount):
                continue
            if q:
                hay = " ".join(str(a.get(k) or "") for k in ("PAYMENT_PURPOSE", "COMMON_COLUMNS_CONTRAGENT",
                                                             "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER",
                                                             "COMMON_COLUMNS_DOC_NUMBER")).casefold()
                if q.casefold() not in hay:
                    continue
            out.append(d)
        out.sort(key=lambda d: (_doc_sort_date(d), d["id"]), reverse=True)
        return out[offset:offset + limit]

    def document(self, client_id: int, doc_id: int) -> dict:
        rows = self._q("SELECT * FROM v1_documents WHERE id = ? AND client_id = ?", (doc_id, client_id))
        if not rows:
            raise V1Error(404, "DOCUMENT_NOT_FOUND", f"Документ id={doc_id} не найден у клиента {client_id}")
        return self._doc_json(rows[0])

    def statement(self, iban: str, client_id: int, date_from=None, date_to=None) -> list[dict]:
        self.balance(iban, client_id)
        sql, args = "SELECT * FROM v1_statement WHERE account = ?", [iban]
        if date_from:
            sql += " AND date >= ?"
            args.append(date_from)
        if date_to:
            sql += " AND date <= ?"
            args.append(date_to)
        return [{"id": f"st-{r['seq']}", "date": r["date"], "direction": r["direction"], "amount": r["amount"],
                 "counterparty": r["counterparty"], "unp": r["unp"], "purpose": r["purpose"],
                 "documentId": r["doc_id"], "origin": r["origin"]}
                for r in self._q(sql + " ORDER BY date DESC, seq DESC", args)]

    def rules(self, client_id: int) -> list[dict]:
        return [dict(r) for r in self._q("SELECT r.*, dep.parent AS depends_on FROM v1_rules r LEFT JOIN v1_rule_dependencies dep ON dep.rule_id=r.id WHERE client_id = ? ORDER BY next_date", (client_id,))]

    # --- идемпотентность --------------------------------------------------------------
    def idem(self, key: str | None, scope: str, payload: dict, fn):
        if not key:
            raise V1Error(400, "IDEMPOTENCY_KEY_REQUIRED", "Нужен заголовок X-Idempotency-Key")
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.lock:
            rows = self._q("SELECT * FROM v1_idem WHERE key = ?", (key,))
            if rows:
                if rows[0]["scope"] != scope or rows[0]["request_hash"] != digest:
                    raise V1Error(409, "IDEMPOTENCY_CONFLICT",
                                  "Повторный запрос с тем же X-Idempotency-Key, но с другими параметрами")
                return rows[0]["status"], json.loads(rows[0]["response"]), True
            status, response = fn()
            self.db.execute("INSERT INTO v1_idem VALUES (?, ?, ?, ?, ?)",
                            (key, scope, digest, status, json.dumps(response, ensure_ascii=False)))
            return status, response, False

    # --- запись -----------------------------------------------------------------------
    def _new_document(self, client_id, service_type, creator, origin="user", rule_id=None) -> int:
        doc_id = self._next("next_doc_id")
        number = str(self._next("next_doc_number"))
        ts = now()
        attributes = [{"enumName": "PAYMENT_TYPE", "value": "1"}, {"enumName": "PAYMENT_URGENCY", "value": "21"},
                      {"enumName": "CHARGES_TYPE", "value": "1"},
                      {"enumName": "COMMON_COLUMNS_DOC_DATE", "value": ts.strftime("%d.%m.%Y")},
                      {"enumName": "COMMON_COLUMNS_DOC_NUMBER", "value": number},
                      {"enumName": "COMMON_COLUMNS_CUSTOMER_UNP", "value": self.client(client_id)["unp"]},
                      {"enumName": "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE", "value": "933"},
                      {"enumName": "COMMON_COLUMNS_CONTRAGENT_BANK_COUNTRY_CODE", "value": "112"}]
        self.db.execute("INSERT INTO v1_documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (doc_id, client_id, "PAYDOCBY", json.dumps(attributes, ensure_ascii=False), 17000,
                         "Не заполнены: " + ", ".join(REQUIRED.values()), 0, creator, client_id, service_type, origin,
                         "draft", 0, 1, None, ts.isoformat(), ts.isoformat(), None, None, rule_id))
        return doc_id

    def create_document(self, client_id: int, body: dict, idem_key: str | None, request_id: str | None):
        self.client(client_id)
        if body.get("docType") != "PAYDOCBY":
            raise V1Error(400, "INVALID_REQUEST", "Поддерживается docType=PAYDOCBY")
        if body.get("serviceType") not in ("MOBILE_CLIENT", "INTERNET_CLIENT"):
            raise V1Error(400, "INVALID_REQUEST", "serviceType: MOBILE_CLIENT или INTERNET_CLIENT")
        if self.ai_stopped and body.get("origin") == "agent":
            raise V1Error(403, "AI_STOPPED", "Оператор остановил ИИ: новые черновики агента не создаются")

        def make():
            doc_id = self._new_document(client_id, body["serviceType"], int(body.get("customerCreatorId") or 0),
                                        origin=body.get("origin") or "user")
            self.audit(request_id, client_id, "document.create", f"document:{doc_id}", "draft",
                       {"serviceType": body["serviceType"], "origin": body.get("origin") or "user"})
            return 201, {"id": doc_id}

        with self.lock:
            status, response, _ = self.idem(idem_key, f"create:{client_id}", body, make)
        return status, response

    def patch_document(self, client_id: int, doc_id: int, body: dict, request_id: str | None) -> dict:
        with self.lock:
            return self._patch(client_id, doc_id, body.get("attributes") or [], body.get("isFavorite"), request_id)

    def _patch(self, client_id, doc_id, attributes_in: list[dict], is_favorite, request_id) -> dict:
        rows = self._q("SELECT * FROM v1_documents WHERE id = ? AND client_id = ?", (doc_id, client_id))
        if not rows:
            raise V1Error(404, "DOCUMENT_NOT_FOUND", f"Документ id={doc_id} не найден")
        row = rows[0]
        if row["status_id"] in FINAL:
            name = STATUSES[row["status_id"]][0]
            raise V1Error(409, "DOCUMENT_LOCKED",
                          f"Редактирование запрещено: документ id={doc_id} находится в статусе '{name}' ({row['status_id']})")
        names = [a.get("enumName") for a in attributes_in]
        if len(names) != len(set(names)):
            raise V1Error(400, "INVALID_REQUEST", "Дублирование одинаковых enumName в одном запросе")
        for n in names:
            if n not in EDITABLE:
                raise V1Error(400, "READ_ONLY_ATTRIBUTE", f"Атрибут {n} нельзя изменить")
        attributes = json.loads(row["attributes"])
        changes = {a["enumName"]: (None if a.get("value") in (None, "") else str(a["value"])) for a in attributes_in}
        problems = self._validate(client_id, {**{x["enumName"]: x["value"] for x in attributes}, **changes}, changes)
        if problems:
            code, message = problems[0]
            raise V1Error(422, code, message, problems=[{"code": c, "message": m} for c, m in problems])
        before = document_hash(attributes)
        for name, value in changes.items():
            _set(attributes, name, value)
        a = {x["enumName"]: x["value"] for x in attributes}
        missing = [label for key, label in REQUIRED.items() if not a.get(key)]
        status_id = 17000 if missing else 17010
        desc = ("Не заполнены: " + ", ".join(missing)) if missing else None
        changed = document_hash(attributes) != before
        version = row["version"] + (1 if changed else 0)
        cp_id = row["counterparty_id"]
        if a.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT"):
            match = [c for c in self.counterparties(client_id) if c["account"] == a["COMMON_COLUMNS_CONTRAGENT_ACCOUNT"]]
            cp_id = match[0]["counterparty_id"] if match else None
        fav = row["is_favorite"] if is_favorite is None else int(bool(is_favorite))
        self.db.execute("UPDATE v1_documents SET attributes = ?, status_id = ?, status_desc = ?, version = ?, "
                        "is_favorite = ?, counterparty_id = ?, stage = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(attributes, ensure_ascii=False), status_id, desc, version, fav, cp_id,
                         "draft", now().isoformat(), doc_id))
        if changed:
            self.db.execute("UPDATE v1_challenges SET used = 1 WHERE doc_id = ? AND used = 0", (doc_id,))
        self.audit(request_id, client_id, "document.patch", f"document:{doc_id}", STATUSES[status_id][0],
                   {"fields": sorted(changes), "version": version})
        return self.document(client_id, doc_id)

    def _validate(self, client_id: int, a: dict, changes: dict) -> list[tuple[str, str]]:
        problems = []
        if "COMMON_COLUMNS_AMOUNT" in changes and changes["COMMON_COLUMNS_AMOUNT"] is not None:
            try:
                parse_money(changes["COMMON_COLUMNS_AMOUNT"])
            except V1Error as e:
                problems.append((e.code, e.message))
        acc = changes.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
        if acc:
            own = self._q("SELECT client_id FROM v1_accounts WHERE iban = ?", (acc,))
            if not own or own[0]["client_id"] != client_id:
                problems.append(("ACCOUNT_NOT_OWNED", "Счёт списания не принадлежит клиенту"))
        cp_acc = changes.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT")
        if cp_acc and (err := validate_iban(cp_acc)):
            problems.append(("INVALID_IBAN", f"Счёт получателя: {err}"))
        unp = changes.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER")
        if unp and not (len(unp) == 9 and unp.isdigit()):
            problems.append(("INVALID_UNP", "УНП получателя: 9 цифр для резидента РБ"))
        cur = changes.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE")
        if cur and cur != "933":
            problems.append(("UNSUPPORTED_CURRENCY", "PAYDOCBY — платёжное поручение только в BYN (код 933)"))
        bic = changes.get("COMMON_COLUMNS_CONTRAGENT_BANK_BIC")
        if bic and len(bic) not in (8, 11):
            problems.append(("INVALID_BIC", "БИК: 8 или 11 символов"))
        return problems

    def issue_confirmation(self, client_id: int, doc_id: int, session: str, request_id: str | None) -> dict:
        """Одноразовый код подтверждения, привязанный к версии и хешу документа и к сессии."""
        with self.lock:
            doc = self.document(client_id, doc_id)
            if doc["status"]["id"] != 17010:
                raise V1Error(409, "DOCUMENT_NOT_READY",
                              f"Подтверждение выдаётся для статуса «Готов к подписанию», сейчас «{doc['status']['name']}»")
            code = secrets.token_urlsafe(18)
            expires = now() + timedelta(seconds=self.challenge_ttl)
            self.db.execute("INSERT OR REPLACE INTO v1_challenges VALUES (?,?,?,?,?,?,0)",
                            (doc_id, doc["version"], doc["documentHash"], _sha(code), session, expires.isoformat()))
            self.audit(request_id, client_id, "confirmation.issue", f"document:{doc_id}", "issued",
                       {"version": doc["version"], "hash": doc["documentHash"][:16]})
            return {"documentId": doc_id, "version": doc["version"], "documentHash": doc["documentHash"],
                    "code": code, "expiresAt": expires.isoformat(timespec="seconds")}

    def sign(self, client_id: int, doc_id: int, body: dict, idem_key: str | None, session: str | None,
             request_id: str | None):
        if body.get("signType") not in ("GOS_ECP", "OTP_SMS", "DEMO_CONFIRM"):
            raise V1Error(400, "INVALID_REQUEST", "signType: GOS_ECP, OTP_SMS или DEMO_CONFIRM")
        if not body.get("signature"):
            raise V1Error(400, "INVALID_REQUEST", "Нужна подпись или код подтверждения (signature)")

        def make():
            rows = self._q("SELECT * FROM v1_documents WHERE id = ? AND client_id = ?", (doc_id, client_id))
            if not rows:
                raise V1Error(404, "DOCUMENT_NOT_FOUND", f"Документ id={doc_id} не найден")
            row = rows[0]
            if row["status_id"] != 17010:
                raise V1Error(409, "DOCUMENT_NOT_READY",
                              f"Документ в статусе «{STATUSES[row['status_id']][0]}» подписать нельзя")
            if body["signType"] != "DEMO_CONFIRM":
                raise V1Error(422, "SIGNATURE_INVALID", "В симуляторе принимается только демо-подтверждение "
                                                        "(реальные ЭЦП и SMS не используются)")
            attributes = json.loads(row["attributes"])
            doc_hash = document_hash(attributes)
            ch = self._q("SELECT * FROM v1_challenges WHERE doc_id = ? AND version = ?", (doc_id, row["version"]))
            if not ch or ch[0]["used"] or not secrets.compare_digest(ch[0]["code_hash"], _sha(body["signature"])):
                raise V1Error(422, "SIGNATURE_INVALID", "Код подтверждения недействителен или уже использован")
            ch = ch[0]
            if ch["doc_hash"] != doc_hash:
                raise V1Error(422, "SIGNATURE_INVALID", "Документ изменён после выдачи кода: подпись не соответствует хешу")
            if session is not None and ch["session"] != session:
                raise V1Error(403, "FORBIDDEN", "Код подтверждения выдан другой сессии")
            if datetime.fromisoformat(ch["expires_at"]) <= now():
                self.db.execute("UPDATE v1_challenges SET used = 1 WHERE doc_id = ? AND version = ?", (doc_id, row["version"]))
                raise V1Error(422, "CONFIRMATION_EXPIRED", "Время на подтверждение истекло, подготовьте платёж заново")
            a = {x["enumName"]: x["value"] for x in attributes}
            amount = money(a["COMMON_COLUMNS_AMOUNT"])
            if (err := validate_iban(a["COMMON_COLUMNS_CONTRAGENT_ACCOUNT"])):
                raise V1Error(422, "INVALID_IBAN", f"Счёт получателя: {err}. Банк не примет документ")
            bal = self.balance(a["COMMON_COLUMNS_CUSTOMER_ACCOUNT"], client_id)
            if money(bal["balance"]) < amount:
                raise V1Error(409, "INSUFFICIENT_FUNDS",
                              f"Недостаточно средств: доступно {bal['balance']}, нужно {to_str(amount)}",
                              available=bal["balance"], required=to_str(amount),
                              shortfall=to_str(amount - money(bal["balance"])))
            ts = now()
            self.db.execute("BEGIN")
            try:
                self.db.execute("UPDATE v1_challenges SET used = 1 WHERE doc_id = ? AND version = ?", (doc_id, row["version"]))
                _set(attributes, "COMMON_COLUMNS_DATE_RECEIVED", ru_dt(ts))
                self.db.execute("UPDATE v1_documents SET attributes = ?, status_id = 17020, status_desc = ?, stage = "
                                "'abs_queue', execute_at = ?, signed_by = ?, updated_at = ? WHERE id = ?",
                                (json.dumps(attributes, ensure_ascii=False),
                                 "Принят банком и передан в АБС. Сумма зарезервирована, списание — после исполнения.",
                                 (ts + timedelta(seconds=self.abs_delay)).isoformat(), str(body.get("signerId")),
                                 ts.isoformat(), doc_id))
                self.audit(request_id, client_id, "document.sign", f"document:{doc_id}", "accepted",
                           {"signType": "DEMO_CONFIRM", "version": row["version"], "hash": doc_hash[:16],
                            "amount": to_str(amount), "session": (session or "")[:8]})
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
            return 200, self.document(client_id, doc_id)

        with self.lock:
            status, response, replay = self.idem(idem_key, f"sign:{client_id}:{doc_id}", body, make)
            if replay:
                response = self.document(client_id, doc_id)
        return status, response

    def revoke(self, client_id: int, doc_id: int, request_id: str | None) -> dict:
        with self.lock:
            doc = self.document(client_id, doc_id)
            sid = doc["status"]["id"]
            if sid in (17041, 17060, 17070):
                raise V1Error(409, "DOCUMENT_LOCKED", f"Документ в статусе «{doc['status']['name']}» отозвать нельзя")
            if sid == 17020 and doc["stage"] not in ("abs_queue", "antifraud"):
                raise V1Error(409, "DOCUMENT_LOCKED", "Документ уже передан на исполнение — отзыв невозможен")
            self._set_status(doc_id, 17070, "Отозван клиентом до исполнения. Деньги не списывались, резерв снят.",
                             doc["attributes"])
            self.db.execute("UPDATE v1_challenges SET used = 1 WHERE doc_id = ?", (doc_id,))
            self.audit(request_id, client_id, "document.revoke", f"document:{doc_id}", "revoked", {"from": sid})
            return self.document(client_id, doc_id)

    def _set_status(self, doc_id: int, status_id: int, desc: str | None, attributes: list[dict]) -> None:
        self.db.execute("UPDATE v1_documents SET status_id = ?, status_desc = ?, stage = ?, hold = 0, updated_at = ?, "
                        "attributes = ? WHERE id = ?",
                        (status_id, desc, {17060: "rejected", 17070: "revoked"}.get(status_id), now().isoformat(),
                         json.dumps(attributes, ensure_ascii=False), doc_id))

    # --- правила регулярных платежей -------------------------------------------------
    def create_rule(self, client_id: int, body: dict, request_id: str | None) -> dict:
        cp = self.counterparty(client_id, body["counterpartyId"])
        parse_money(body["amount"])
        if (err := validate_iban(cp["account"])):
            raise V1Error(422, "INVALID_IBAN", f"Счёт получателя: {err}")
        start = date.fromisoformat(body["startDate"])
        if start < now().date():
            raise V1Error(422, "RULE_DATE_PAST", "Первый запуск правила — сегодня или позже")
        if body.get("interval") not in ("weekly", "monthly"):
            raise V1Error(400, "INVALID_REQUEST", "interval: weekly или monthly")
        accounts = self.client(client_id)["accounts"]
        account = body.get("account") or next(iter(accounts), None)
        if account not in accounts:
            raise V1Error(422, "ACCOUNT_NOT_OWNED", "Выберите собственный счёт")
        parent = body.get("dependsOn")
        if parent and not self._q("SELECT 1 FROM v1_rules WHERE id=? AND client_id=? AND interval=? AND next_date=?",
                                  (parent, client_id, body["interval"], start.isoformat())):
            raise V1Error(422, "RULE_DEPENDENCY", "Для связанных правил выберите одинаковую дату и периодичность")
        rule_id = "rule-" + secrets.token_hex(4)
        with self.lock:
            self.db.execute("INSERT INTO v1_rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (rule_id, client_id, cp["counterparty_id"], account, to_str(body["amount"]),
                             body["purpose"][:200], body["interval"], start.isoformat(), start.day, "pending", "user",
                             now().isoformat()))
            if parent:
                self.db.execute("INSERT INTO v1_rule_dependencies VALUES (?,?)", (rule_id, parent))
            self.audit(request_id, client_id, "rule.create", f"rule:{rule_id}", "pending",
                       {"amount": to_str(body["amount"]), "interval": body["interval"], "start": start.isoformat()})
        return next(r for r in self.rules(client_id) if r["id"] == rule_id)

    def update_rule(self, client_id: int, rule_id: str, action: str, request_id: str | None) -> dict:
        with self.lock:
            rows = self._q("SELECT * FROM v1_rules WHERE id = ? AND client_id = ?", (rule_id, client_id))
            if not rows:
                raise V1Error(404, "RULE_NOT_FOUND", "Правило не найдено")
            state = {"activate": "active", "resume": "active", "pause": "paused"}.get(action)
            if not state:
                raise V1Error(400, "INVALID_REQUEST", "action: activate, pause или resume")
            if action == "pause" and rows[0]["state"] != "active":
                raise V1Error(409, "RULE_STATE_CONFLICT", "Приостановить можно только активное правило")
            self.db.execute("UPDATE v1_rules SET state = ? WHERE id = ?", (state, rule_id))
            self.audit(request_id, client_id, f"rule.{action}", f"rule:{rule_id}", state, {})
        self.tick()
        return next(r for r in self.rules(client_id) if r["id"] == rule_id)


def next_occurrence(current: date, interval: str, anchor_day: int, today: date) -> date:
    """Следующая дата после current: неделя или месяц с учётом последнего дня месяца.

    Если пропущено несколько периодов (сервер был выключен), создаём один просроченный черновик
    и переносим правило сразу на ближайшую будущую дату — без пачки дублей.
    """
    from calendar import monthrange
    nxt = current
    while nxt <= today:
        if interval == "weekly":
            nxt = nxt + timedelta(days=7)
        else:
            idx = nxt.year * 12 + nxt.month  # следующий месяц
            year, month = divmod(idx, 12)
            month += 1
            nxt = date(year, month, min(anchor_day, monthrange(year, month)[1]))
    return nxt


def _payment_fields(cp: dict, account: str, amount: str, purpose: str) -> list[dict]:
    return [{"enumName": k, "value": v} for k, v in {
        "COMMON_COLUMNS_CUSTOMER_ACCOUNT": account, "COMMON_COLUMNS_AMOUNT": to_str(amount),
        "PAYMENT_PURPOSE": purpose, "COMMON_COLUMNS_CONTRAGENT": cp["name"],
        "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": cp["unp"],
        "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": cp["account"], "CONTRAGENT_BANK_NAME": cp["bank"],
        "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": cp["bic"]}.items()]


def payment_fields(cp: dict, account: str, amount: str, purpose: str) -> list[dict]:
    return _payment_fields(cp, account, amount, purpose)


def _doc_sort_date(d: dict) -> str:
    a = {x["enumName"]: x["value"] for x in d["attributes"]}
    when = parse_ru_date(a.get("COMMON_COLUMNS_DOC_DATE"))
    return when.isoformat() if when else ""


def _set(attributes: list[dict], name: str, value) -> None:
    for x in attributes:
        if x["enumName"] == name:
            x["value"] = value
            return
    attributes.append({"enumName": name, "value": value})


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _mask(iban: str) -> str:
    return f"{iban[:4]}••••{iban[-4:]}" if iban else ""
