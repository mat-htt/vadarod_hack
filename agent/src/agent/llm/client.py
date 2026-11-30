"""Клиент к любому OpenAI-совместимому API: OpenAI, OpenRouter, LM Studio, vLLM.

Без SDK — один POST /chat/completions через httpx, чтобы в тестах легко подменить сеть.
"""

import time

import httpx


class LLMError(Exception):
    pass


class ChatClient:
    def __init__(self, base_url: str, model: str, api_key: str | None = None,
                 http: httpx.Client | None = None, timeout: float = 60):
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.http = http or httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout)
        self.last_ms = 0

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        """Ответ модели: {"role": "assistant", "content": ..., "tool_calls": [...]}"""
        started = time.perf_counter()
        try:
            resp = self.http.post("/chat/completions", json={
                "model": self.model, "messages": messages, "tools": tools,
                "tool_choice": "auto", "temperature": 0,
            })
        except httpx.HTTPError as exc:
            raise LLMError(f"модель не отвечает: {exc.__class__.__name__}") from exc
        self.last_ms = round((time.perf_counter() - started) * 1000)
        if resp.status_code >= 400:
            raise LLMError(f"модель вернула {resp.status_code}: {resp.text[:200]}")
        try:
            return resp.json()["choices"][0]["message"]
        except (ValueError, KeyError, IndexError) as exc:
            raise LLMError("неожиданный формат ответа модели") from exc
