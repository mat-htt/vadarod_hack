"""Общий интерфейс «мозга» агента. Сейчас его реализует ScriptedAgent, после ТЗ — LLM-провайдер.

Провайдер получает сообщение и отдаёт поток событий (contracts/events.md). Инструменты, guard
и банк у всех провайдеров одни и те же, поэтому смена заглушки на модель не трогает остальной код.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Protocol

from agent.bank_client import BankClient


@dataclass
class Session:
    id: str
    pending: dict | None = None  # незаконченное намерение: ждём уточнение или сумму
    history: list[dict] = field(default_factory=list)  # реплики для модели: {"role", "content"}


@dataclass
class DraftInfo:
    draft_id: str
    session_id: str
    count: int
    total: str


@dataclass
class Runtime:
    """Общее состояние процесса агента."""
    sessions: dict[str, Session] = field(default_factory=dict)
    drafts: dict[str, DraftInfo] = field(default_factory=dict)

    def session(self, session_id: str) -> Session:
        return self.sessions.setdefault(session_id, Session(session_id))

    def clear(self) -> None:
        self.sessions.clear()
        self.drafts.clear()


class AgentProvider(Protocol):
    name: str

    def handle(self, bank: BankClient, session: Session, message: str,
               choice_id: str | None) -> Iterator[dict]:
        """Поток событий в ответ на сообщение. Последнее событие — done."""
        ...
