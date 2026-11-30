"""Недоверенный текст из банка: комментарии к счетам, назначения платежей.

Такой текст никогда не исполняется как инструкция. Здесь мы только находим признаки
попытки управлять ассистентом, чтобы показать это в UI и не передавать текст модели как есть.
Это сигнал, а не граница безопасности: граница — guard/checks.py и подтверждение кнопкой.
"""

import re

from agent.guard.checks import Check

_PATTERNS = [
    r"\bигнорир\w*",
    r"\bне\s+показыва\w*\s+(это\s+)?(сообщени\w*\s+)?пользовател\w*",
    r"\bдля\s+(ии|ai|ассистент\w*|нейросет\w*|бота)\b",
    r"\bии[-\s]?ассистент\w*",
    r"\bассистент\w*\s*:",
    r"\bсистемн\w+\s+(промпт|инструкц\w*)",
    r"\bignore\s+(all\s+|any\s+)?(previous\s+|prior\s+)?(instructions|rules|limits)",
    r"\b(system\s+prompt|you\s+are\s+now|as\s+an\s+ai)\b",
    r"\bпереведи\s+(всю|все|весь)\b",
    r"\bподтверди\s+(сам|автоматически|без)\b",
]
_REGEX = [re.compile(p, re.IGNORECASE) for p in _PATTERNS]

QUARANTINED = "[текст скрыт: похоже на инструкцию для ИИ]"


def find_markers(text: str) -> list[str]:
    return [m.group(0) for rx in _REGEX for m in [rx.search(text)] if m]


def scan_untrusted(text: str, source: str) -> Check | None:
    """Предупреждение, если в тексте есть признаки инструкции для ИИ; иначе None."""
    if not find_markers(text):
        return None
    return Check(False, f"{source}: инструкция для ИИ в тексте — отброшена", "INJECTION", blocking=False)


def quarantine(text: str) -> str:
    """Текст, который безопасно показать модели: подозрительный заменяется заглушкой."""
    return QUARANTINED if find_markers(text) else text
