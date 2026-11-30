import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (role TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, role TEXT NOT NULL REFERENCES users(role), expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS idempotency (
    scope TEXT NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
    PRIMARY KEY (scope, key)
);
CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, iban TEXT NOT NULL, balance INTEGER NOT NULL CHECK(balance >= 0));
CREATE TABLE IF NOT EXISTS counterparties (id TEXT PRIMARY KEY, name TEXT NOT NULL, unp TEXT NOT NULL UNIQUE, iban TEXT NOT NULL UNIQUE, category TEXT NOT NULL, aliases TEXT NOT NULL, decline INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), date TEXT NOT NULL,
    name TEXT NOT NULL, amount INTEGER NOT NULL, category TEXT NOT NULL, purpose TEXT NOT NULL,
    payment_id TEXT
);
CREATE INDEX IF NOT EXISTS tx_account_date ON transactions(account_id, date DESC);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, role TEXT NOT NULL, state TEXT NOT NULL, pending TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
    speaker TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
    account_id TEXT NOT NULL REFERENCES accounts(id), status TEXT NOT NULL, reserve INTEGER NOT NULL,
    total INTEGER NOT NULL, created TEXT NOT NULL, reason TEXT, token_hash TEXT,
    validation TEXT, total_after INTEGER
);
CREATE TABLE IF NOT EXISTS payment_items (
    id INTEGER PRIMARY KEY, payment_id TEXT NOT NULL REFERENCES payments(id),
    counterparty_id TEXT NOT NULL REFERENCES counterparties(id), amount INTEGER NOT NULL,
    purpose TEXT NOT NULL, method TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recurring_rules (
    id TEXT PRIMARY KEY, role TEXT NOT NULL REFERENCES users(role),
    counterparty_id TEXT NOT NULL REFERENCES counterparties(id), amount INTEGER NOT NULL CHECK(amount > 0),
    purpose TEXT NOT NULL, interval TEXT NOT NULL, state TEXT NOT NULL, next_date TEXT NOT NULL, anchor_day INTEGER NOT NULL,
    last_conversation TEXT REFERENCES conversations(id)
);
CREATE INDEX IF NOT EXISTS rule_schedule ON recurring_rules(state, next_date);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_conversation ON audit_events(conversation_id, id);
"""


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def json_data(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def iban_value(account: int):
    body = f"MOCK3012{account:016d}"
    check_digits = 98 - int("".join(str(ord(c) - 55) if c.isalpha() else c for c in body + "BY00")) % 97
    return f"BY{check_digits:02d}{body}"


def unp_value(prefix: str):
    weights = (29, 23, 19, 17, 13, 7, 5, 3)
    check = sum(int(n) * weight for n, weight in zip(prefix, weights)) % 11
    return prefix + str(check)


def seed(conn):
    conn.executemany("INSERT OR IGNORE INTO users(role) VALUES (?)", [("business_user",), ("admin",)])
    conn.execute("INSERT OR IGNORE INTO settings VALUES ('stopped','false')")
    conn.execute("INSERT OR IGNORE INTO settings VALUES ('tax_mode','demo_income')")
    if conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
        return
    conn.execute("INSERT INTO accounts VALUES (?,?,?,?)", ("business", "Основной расчётный счёт", iban_value(1), 1_248_050))
    entries = [
        ("sidorov", "ИП Сидоров Александр", "10000000", "Аренда", "ип сидоров|сидоров|аренда|александр", 0),
        ("sidorova", "ИП Сидоров Андрей", "10000002", "Услуги", "ип сидоров|сидоров|андрей", 0),
        ("vector", "ООО Вектор", "10000003", "Поставщики", "вектор|ооо вектор|вектору", 0),
        ("orbit", "ООО Орбита", "10000004", "Подписки", "орбита|орбиту|ооо орбита", 0),
        ("decline", "ООО Стоп Сервис", "10000005", "Услуги", "стоп сервис|отказ банка|стоп сервису", 1),
        ("erip", "ЕРИП · тестовый поставщик", "10000006", "Коммунальные услуги", "ерип|erip", 0),
    ]
    for index, (identifier, name, prefix, category, aliases, decline) in enumerate(entries, 10):
        conn.execute("INSERT INTO counterparties VALUES (?,?,?,?,?,?,?)",
                     (identifier, name, unp_value(prefix), iban_value(index), category, aliases, decline))
    rows = [
        (0, "ООО Формат", 245000, "Продажи", "Оплата услуг по счёту №231"),
        (0, "ООО Вектор", -85000, "Поставщики", "Оплата материалов по счёту №17"),
        (1, "ИП Сидоров Александр", -120000, "Аренда", "Аренда офиса"),
        (2, "Студия Маяк", 185000, "Продажи", "Разработка сайта"),
        (3, "ООО Орбита", -13500, "Подписки", "Облачные сервисы"),
        (5, "ООО Формат", 325000, "Продажи", "Аванс за проект"),
        (6, "ЕРИП", -47650, "Коммунальные услуги", "Связь и коммунальные услуги"),
        (9, "ООО Орбита", -51000, "Подписки", "Сопровождение сервиса"),
    ]
    for index, (days, name, cents, category, purpose) in enumerate(rows, 1):
        date = (datetime.now(UTC) - timedelta(days=days, minutes=index)).isoformat(timespec="milliseconds")
        conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,NULL)",
                     (f"seed-{index}", "business", date, name, cents, category, purpose))


class Store:
    def __init__(self, database: Path, audit: Path):
        self.database, self.audit = database, audit

    @contextmanager
    def connection(self, *, write=False):
        conn = sqlite3.connect(self.database, timeout=20, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.audit.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.database, timeout=20)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
        finally:
            conn.close()
        with self.connection(write=True) as conn:
            seed(conn)
        self.flush_audit()

    def flush_audit(self):
        # Serialize file writers with the same SQLite writer lock used for events.
        # Recover the last complete JSONL entry if the process stopped mid-write.
        with self.connection(write=True) as conn, self.audit.open("a+b") as log:
            log.seek(0, os.SEEK_END)
            end = log.tell()
            last = b""
            while end:
                start = max(end - 65536, 0)
                log.seek(start)
                chunk = log.read(end - start)
                boundary = chunk.rfind(b"\n", 0, len(chunk) - (1 if not last and chunk.endswith(b"\n") else 0))
                if boundary >= 0 or start == 0:
                    last = chunk[boundary + 1:] + last
                    break
                last = chunk + last
                end = start
            if last and not last.endswith(b"\n"):
                log.seek(0, os.SEEK_END)
                log.truncate(log.tell() - len(last))
                end = log.tell()
                log.seek(0)
                last = log.read(end).splitlines()[-1] if end else b""
            last_id = json.loads(last)["id"] if last else 0
            for event in conn.execute("SELECT id,payload FROM audit_events WHERE id>? ORDER BY id", (last_id,)):
                entry = json.loads(event["payload"])
                line = json_data({"id": event["id"], **entry}) + "\n"
                log.write(line.encode("utf-8"))
            log.flush()
            os.fsync(log.fileno())
