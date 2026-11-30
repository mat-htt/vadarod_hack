import re

from .providers import VERSION
from .store import json_data, now

MASKED_FIELDS = {"query", "name", "purpose", "message", "confirmation_token", "token_hash", "aliases", "text", "requisites_iban"}
UNP = re.compile(r"(?<!\d)\d{9}(?!\d)")
IBAN = re.compile(r"BY\s*[0-9]{2}(?:\s*[A-Z0-9]){24}", re.I)


def redact(value, field=""):
    if field in MASKED_FIELDS:
        return "[скрыто]"
    if isinstance(value, dict):
        return {key: redact(part, key) for key, part in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str) and field in {"unp", "iban"}:
        return "••••" + value[-4:]
    if isinstance(value, str):
        return UNP.sub("•••••••••", IBAN.sub("BY••••", value))
    return value


class Audit:
    def __init__(self, conn, conversation_id, key, role, model):
        self.conn, self.conversation_id = conn, conversation_id
        self.key, self.role, self.model = key, role, model
        self.usage = {}

    def step(self, state, tool, arguments, result, decision, *, outcome="ok", duration_ms=None):
        entry = {
            "timestamp": now(), "conversation_id": self.conversation_id, "role": self.role,
            "state": state, "tool": tool, "arguments": redact(arguments), "result": redact(result),
            "outcome": outcome, "decision": decision, "model_name": self.model, "prompt_version": VERSION,
            "token_usage": self.usage, "idempotency_key": self.key,
        }
        if duration_ms is not None:
            entry["duration_ms"] = duration_ms
        self.conn.execute("INSERT INTO audit_events(conversation_id,payload) VALUES (?,?)",
                          (self.conversation_id, json_data(entry)))
