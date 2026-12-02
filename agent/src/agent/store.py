"""Хранилище агента (SQLite): сессии, чаты, события, прогоны с объяснениями, подтверждения, журнал.

Банковское состояние (деньги, документы) здесь не хранится — только в банке.
Код подтверждения платежа живёт только здесь, на сервере: ни модель, ни браузер его не видят.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

MINSK = timezone(timedelta(hours=3))
DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "agent.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, client_id INTEGER, locale TEXT, created TEXT, seen TEXT);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, session_id TEXT, client_id INTEGER, title TEXT, state TEXT, pending TEXT, context TEXT,
    created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS events (conv_id TEXT, run_id TEXT, seq INTEGER, body TEXT, PRIMARY KEY (conv_id, seq));
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, conv_id TEXT, intent TEXT, provider TEXT, model TEXT, prompt_version TEXT, status TEXT,
    explanation TEXT, started TEXT, finished TEXT, ms INTEGER);
CREATE TABLE IF NOT EXISTS confirmations (
    doc_id INTEGER, version INTEGER, doc_hash TEXT, code TEXT, session_id TEXT, conv_id TEXT, run_id TEXT,
    client_id INTEGER, expires TEXT, state TEXT, PRIMARY KEY (doc_id, version));
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, run_id TEXT, conv_id TEXT, session TEXT,
    client_id INTEGER, action TEXT, tool TEXT, request_id TEXT, endpoint TEXT, status INTEGER, ms INTEGER,
    result TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS payment_templates (
    id TEXT PRIMARY KEY, client_id INTEGER NOT NULL, fingerprint TEXT NOT NULL, doc_id INTEGER NOT NULL,
    name TEXT NOT NULL, payee TEXT NOT NULL, amount TEXT NOT NULL, purpose TEXT NOT NULL,
    UNIQUE (client_id, fingerprint));
CREATE TABLE IF NOT EXISTS payment_usage (
    client_id INTEGER NOT NULL, doc_id INTEGER NOT NULL, fingerprint TEXT NOT NULL,
    PRIMARY KEY (client_id, doc_id));
CREATE INDEX IF NOT EXISTS payment_usage_frequency ON payment_usage(client_id, fingerprint);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""

_MASK_IBAN = re.compile(r"\bBY\d{2}[A-Z]{4}\d{4}[A-Z0-9]{12}([A-Z0-9]{4})\b")


def now() -> str:
    return datetime.now(MINSK).isoformat(timespec="seconds")


def mask(text: str) -> str:
    """Маскирование для журнала и экспорта: IBAN → BY••…1234."""
    return _MASK_IBAN.sub(lambda m: f"BY••••{m.group(1)}", text)


def opaque(session_id: str | None) -> str:
    return hashlib.sha256((session_id or "").encode()).hexdigest()[:12]


class AgentStore:
    def __init__(self, path: str | Path | None = None):
        path = Path(path or os.environ.get("AGENT_DB") or DEFAULT_DB)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)

    def _q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _x(self, sql, args=()):
        with self.lock:
            self.db.execute(sql, args)

    def reset(self) -> None:
        with self.lock:
            for t in ("sessions", "conversations", "events", "runs", "confirmations", "audit", "payment_templates", "payment_usage"):
                self.db.execute(f"DELETE FROM {t}")

    def record_payment_usage(self, client_id, doc_id, fingerprint):
        with self.lock:
            self._x("INSERT OR IGNORE INTO payment_usage VALUES (?, ?, ?)", (client_id, doc_id, fingerprint))
            count = self._q("SELECT COUNT(*) AS n FROM payment_usage WHERE client_id=? AND fingerprint=?",
                            (client_id, fingerprint))[0]["n"]
            saved = self._q("SELECT 1 FROM payment_templates WHERE client_id=? AND fingerprint=?",
                            (client_id, fingerprint))
            return count >= 2 and not saved

    def save_payment_template(self, client_id, doc_id, fingerprint, name, payee, amount, purpose):
        with self.lock:
            self._x("INSERT OR IGNORE INTO payment_templates VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (secrets.token_hex(8), client_id, fingerprint, doc_id, name, payee, amount, purpose))
            return dict(self._q("SELECT * FROM payment_templates WHERE client_id=? AND fingerprint=?",
                                (client_id, fingerprint))[0])

    def payment_templates(self, client_id):
        return [dict(row) for row in self._q("SELECT * FROM payment_templates WHERE client_id=? ORDER BY name,id",
                                             (client_id,))]

    def payment_template(self, client_id, template_id):
        rows = self._q("SELECT * FROM payment_templates WHERE client_id=? AND id=?", (client_id, template_id))
        return dict(rows[0]) if rows else None

    def delete_payment_template(self, client_id, template_id):
        self._x("DELETE FROM payment_templates WHERE client_id=? AND id=?", (client_id, template_id))

    # --- настройки (активный профиль модели, стоп ИИ) ---------------------------------
    def setting(self, key: str, default=None):
        rows = self._q("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, key: str, value) -> None:
        self._x("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value)))

    # --- сессии -----------------------------------------------------------------------
    def create_session(self, client_id: int, locale: str) -> str:
        sid = secrets.token_urlsafe(24)
        self._x("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", (sid, client_id, locale, now(), now()))
        return sid

    def session(self, sid: str | None) -> dict | None:
        if not sid:
            return None
        rows = self._q("SELECT * FROM sessions WHERE id = ?", (sid,))
        if not rows:
            return None
        self._x("UPDATE sessions SET seen = ? WHERE id = ?", (now(), sid))
        return dict(rows[0])

    def update_session(self, sid: str, **fields) -> None:
        for k, v in fields.items():
            if k in ("client_id", "locale"):
                self._x(f"UPDATE sessions SET {k} = ? WHERE id = ?", (v, sid))

    # --- чаты -------------------------------------------------------------------------
    def create_conversation(self, session_id: str, client_id: int, title: str = "") -> dict:
        cid = "c_" + secrets.token_hex(6)
        self._x("INSERT INTO conversations VALUES (?,?,?,?,?,?,?,?,?)",
                (cid, session_id, client_id, title, "idle", None, "{}", now(), now()))
        return self.conversation(cid, session_id)

    def conversation(self, conv_id: str, session_id: str) -> dict | None:
        rows = self._q("SELECT * FROM conversations WHERE id = ? AND session_id = ?", (conv_id, session_id))
        if not rows:
            return None
        c = dict(rows[0])
        c["pending"] = json.loads(c["pending"]) if c["pending"] else None
        c["context"] = json.loads(c["context"] or "{}")
        return c

    def conversations(self, session_id: str, client_id: int) -> list[dict]:
        rows = self._q("SELECT id, title, state, updated FROM conversations WHERE session_id = ? AND client_id = ? "
                       "ORDER BY updated DESC LIMIT 50", (session_id, client_id))
        return [dict(r) for r in rows]

    def save_conversation(self, conv: dict) -> None:
        self._x("UPDATE conversations SET title = ?, state = ?, pending = ?, context = ?, updated = ? WHERE id = ?",
                (conv.get("title") or "", conv.get("state") or "idle",
                 json.dumps(conv["pending"], ensure_ascii=False) if conv.get("pending") else None,
                 json.dumps(conv.get("context") or {}, ensure_ascii=False), now(), conv["id"]))

    def add_event(self, conv_id: str, run_id: str, event: dict) -> None:
        with self.lock:
            seq = self.db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE conv_id = ?", (conv_id,)).fetchone()[0]
            self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?)", (conv_id, run_id, seq, json.dumps(event, ensure_ascii=False)))

    def events(self, conv_id: str) -> list[dict]:
        return [json.loads(r["body"]) for r in self._q("SELECT body FROM events WHERE conv_id = ? ORDER BY seq", (conv_id,))]

    # --- прогоны и объяснения ---------------------------------------------------------
    def start_run(self, run_id: str, conv_id: str, intent: str, provider: str, model: str | None, prompt_version: str):
        self._x("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, conv_id, intent, provider, model, prompt_version, "running", None, now(), None, None))

    def finish_run(self, run_id: str, status: str, explanation: dict | None, ms: int) -> None:
        self._x("UPDATE runs SET status = ?, explanation = ?, finished = ?, ms = ? WHERE id = ?",
                (status, json.dumps(explanation, ensure_ascii=False) if explanation else None, now(), ms, run_id))

    def last_explanation(self, conv_id: str) -> dict | None:
        rows = self._q("SELECT * FROM runs WHERE conv_id = ? AND explanation IS NOT NULL AND intent != 'why' "
                       "ORDER BY started DESC, rowid DESC LIMIT 1", (conv_id,))
        if not rows:
            return None
        return {"run_id": rows[0]["id"], "intent": rows[0]["intent"], **json.loads(rows[0]["explanation"])}

    def run_explanation(self, run_id: str) -> dict | None:
        rows = self._q("SELECT * FROM runs WHERE id = ?", (run_id,))
        if not rows or not rows[0]["explanation"]:
            return None
        return {"run_id": run_id, "intent": rows[0]["intent"], **json.loads(rows[0]["explanation"])}

    # --- подтверждения ----------------------------------------------------------------
    def put_confirmation(self, doc_id, version, doc_hash, code, session_id, conv_id, run_id, client_id, expires):
        self._x("INSERT OR REPLACE INTO confirmations VALUES (?,?,?,?,?,?,?,?,?,?)",
                (doc_id, version, doc_hash, code, session_id, conv_id, run_id, client_id, expires, "awaiting"))

    def confirmation(self, doc_id: int, version: int) -> dict | None:
        rows = self._q("SELECT * FROM confirmations WHERE doc_id = ? AND version = ?", (doc_id, version))
        return dict(rows[0]) if rows else None

    def pending_confirmations(self, session_id: str, conv_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM confirmations WHERE session_id = ? AND state = 'awaiting'"
        args = [session_id]
        if conv_id:
            sql += " AND conv_id = ?"
            args.append(conv_id)
        return [dict(r) for r in self._q(sql, args)]

    def set_confirmation_state(self, doc_id: int, version: int, state: str) -> bool:
        """Атомарный переход: возвращает False, если состояние уже не awaiting (защита от двойного клика)."""
        with self.lock:
            cur = self.db.execute("UPDATE confirmations SET state = ? WHERE doc_id = ? AND version = ? AND state = 'awaiting'",
                                  (state, doc_id, version))
            return cur.rowcount == 1

    def force_confirmation_state(self, doc_id: int, version: int, state: str) -> None:
        self._x("UPDATE confirmations SET state = ? WHERE doc_id = ? AND version = ?", (state, doc_id, version))

    # --- структурированный журнал -----------------------------------------------------
    def log(self, kind: str, action: str, *, run_id=None, conv_id=None, session=None, client_id=None, tool=None,
            request_id=None, endpoint=None, status=None, ms=None, result=None, data: dict | None = None) -> None:
        self._x("INSERT INTO audit (ts, kind, run_id, conv_id, session, client_id, action, tool, request_id, endpoint, "
                "status, ms, result, data) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (now(), kind, run_id, conv_id, opaque(session) if session else None, client_id, action, tool, request_id,
                 mask(endpoint or "") or None, status, ms, result,
                 mask(json.dumps(data or {}, ensure_ascii=False))))

    def audit(self, client_id: int | None = None, conv_id: str | None = None, limit: int = 300,
              kinds: tuple[str, ...] | None = None) -> list[dict]:
        sql, args = "SELECT * FROM audit WHERE 1=1", []
        if client_id is not None:
            sql += " AND client_id = ?"
            args.append(client_id)
        if conv_id:
            sql += " AND conv_id = ?"
            args.append(conv_id)
        if kinds:
            sql += f" AND kind IN ({','.join('?' * len(kinds))})"
            args += list(kinds)
        rows = self._q(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit))
        return [{**dict(r), "data": json.loads(r["data"] or "{}")} for r in rows]
