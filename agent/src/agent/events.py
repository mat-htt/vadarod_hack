"""События агент → UI по contracts/events.md."""

import json
import threading
from datetime import datetime, timedelta, timezone

MINSK = timezone(timedelta(hours=3))


def now_iso() -> str:
    return datetime.now(MINSK).isoformat(timespec="seconds")


class Events:
    """Создаёт события потока с id e1, e2… и временем."""

    def __init__(self):
        self._n = 0

    def make(self, type_: str, **fields) -> dict:
        self._n += 1
        event = {"type": type_, "id": f"e{self._n}", "ts": now_iso()}
        event.update({k: v for k, v in fields.items() if v is not None})
        return event

    def plan(self, steps: list[str]) -> dict:
        return self.make("plan", steps=steps)

    def step(self, step_id: str, kind: str, title: str, summary: str, status: str = "done",
             detail: str | None = None, ms: int | None = None, checks: list[dict] | None = None,
             confidence: list[dict] | None = None) -> dict:
        return self.make("step", step_id=step_id, kind=kind, title=title, summary=summary, status=status,
                         detail=detail, ms=ms, checks=checks, confidence=confidence)

    def message(self, text: str, sources: list[dict] | None = None, chart: dict | None = None) -> dict:
        return self.make("message", text=text, sources=sources or [], chart=chart)

    def clarify(self, question: str, options: list[dict]) -> dict:
        return self.make("clarify", question=question, options=options)

    def error(self, code: str, reason: str, options: list[str]) -> dict:
        return self.make("error", code=code, reason=reason, options=options)

    def audit(self, text: str) -> dict:
        return self.make("audit", text=text)

    def done(self) -> dict:
        return self.make("done")


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


class AuditLog:
    """Журнал аудита в памяти процесса. Новые записи сверху."""

    def __init__(self):
        self._items: list[dict] = []
        self._lock = threading.Lock()

    def add(self, text: str, kind: str) -> None:
        with self._lock:
            self._items.insert(0, {"ts": now_iso(), "text": text, "kind": kind})

    def list(self) -> list[dict]:
        with self._lock:
            return list(self._items)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
