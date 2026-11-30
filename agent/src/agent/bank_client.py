"""HTTP-клиент к mock-банку. Агент знает о банке только то, что отдаёт его API."""

import json
import time
from dataclasses import dataclass

import httpx


class BankAPIError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass
class Call:
    """Один запрос к банку — для панели «Ход агента»."""
    method: str
    path: str
    status: int
    ms: int
    brief: str

    def detail(self) -> str:
        return f"{self.method} {self.path}\n→ {self.status} {self.brief}"


SECRET_KEYS = {"token"}


def _redact(data):
    """Токен подтверждения не попадает ни в журнал запросов, ни в панель шагов."""
    if isinstance(data, dict):
        return {k: ("•••" if k in SECRET_KEYS else _redact(v)) for k, v in data.items()}
    if isinstance(data, list):
        return [_redact(v) for v in data]
    return data


def _brief(data) -> str:
    if isinstance(data, list):
        return f"[{len(data)} записей]"
    text = json.dumps(_redact(data), ensure_ascii=False)
    return text if len(text) <= 160 else text[:157] + "…"


class BankClient:
    def __init__(self, http: httpx.Client):
        self.http = http
        self.calls: list[Call] = []

    def _request(self, method: str, path: str, **kwargs):
        started = time.perf_counter()
        try:
            resp = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise BankAPIError("BANK_UNAVAILABLE", f"Банк не отвечает: {exc.__class__.__name__}", 503) from exc
        ms = round((time.perf_counter() - started) * 1000)
        query = str(httpx.QueryParams(kwargs.get("params") or {}))
        shown_path = f"{path}?{query}" if query else path
        try:
            data = resp.json()
        except ValueError:
            data = {"error": {"code": "BANK_UNAVAILABLE", "message": "Банк вернул не JSON"}}
        self.calls.append(Call(method, shown_path, resp.status_code, ms, _brief(data)))
        if resp.status_code >= 400:
            err = data.get("error", {}) if isinstance(data, dict) else {}
            raise BankAPIError(err.get("code", "BANK_UNAVAILABLE"), err.get("message", "Ошибка банка"),
                               resp.status_code)
        return data

    @property
    def last_call(self) -> Call:
        return self.calls[-1]

    def account(self) -> dict:
        return self._request("GET", "/accounts/me")

    def set_tax_regime(self, regime: str) -> dict:
        return self._request("PATCH", "/accounts/me", json={"tax_regime": regime})

    def balance(self) -> dict:
        return self._request("GET", "/accounts/me/balance")

    def transactions(self, **filters) -> list[dict]:
        params = {k: v for k, v in filters.items() if v}
        return self._request("GET", "/transactions", params=params)

    def counterparties(self, q: str | None = None) -> list[dict]:
        return self._request("GET", "/counterparties", params={"q": q} if q else None)

    def counterparty(self, cp_id: str) -> dict:
        return self._request("GET", f"/counterparties/{cp_id}")

    def erip_services(self, q: str | None = None) -> list[dict]:
        return self._request("GET", "/erip/services", params={"q": q} if q else None)

    def erip_service(self, service_id: str) -> dict:
        return self._request("GET", f"/erip/services/{service_id}")

    def invoices(self, status: str = "unpaid") -> list[dict]:
        return self._request("GET", "/invoices", params={"status": status})

    def prepare(self, items: list[dict], idempotency_key: str) -> dict:
        return self._request("POST", "/payments/prepare",
                             json={"items": items, "idempotency_key": idempotency_key})

    def confirm(self, draft_id: str, token: str) -> dict:
        """Только для API подтверждения, которое вызывает кнопка в UI. У агента этого инструмента нет."""
        return self._request("POST", "/payments/confirm", json={"draft_id": draft_id, "token": token})

    def reset(self) -> dict:
        return self._request("POST", "/admin/reset")

    def fail_next(self, code: str) -> dict:
        """Демо: следующий запрос к банку вернёт ошибку code."""
        return self._request("POST", "/admin/fail-next", json={"code": code})
