"""HTTP-клиент агента к банку /api/v1 (спецификация организаторов).

Каждый вызов: короткоживущий JWT только на одного клиента и сессию, новый X-Request-ID,
замер времени. Вызовы складываются в calls — из них строятся шаги трассы и ссылки на источники.
"""

from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass, field

import httpx
from ipcore import jwt

DEV_SECRET = "dev-only-secret-change-me"


def bank_secret() -> str:
    return os.environ.get("BANK_JWT_SECRET") or DEV_SECRET


class BankV1Error(Exception):
    def __init__(self, status: int, code: str, message: str, body: dict | None = None, call: "Call | None" = None):
        super().__init__(message)
        self.status, self.code, self.message, self.body, self.call = status, code, message, body or {}, call

    @property
    def unavailable(self) -> bool:
        return self.status in (500, 502, 503, 504) or self.code in ("NETWORK", "TIMEOUT")


@dataclass
class Call:
    method: str
    path: str
    status: int
    ms: int
    request_id: str
    query: dict = field(default_factory=dict)
    code: str | None = None

    @property
    def ref(self) -> str:
        q = "&".join(f"{k}={v}" for k, v in self.query.items() if v not in (None, ""))
        return f"{self.method} {self.path}{'?' + q if q else ''}"

    def to_json(self) -> dict:
        return {"method": self.method, "path": self.path, "query": self.query, "status": self.status, "ms": self.ms,
                "requestId": self.request_id, "code": self.code, "ref": self.ref}


class BankV1:
    def __init__(self, http: httpx.Client, client_id: int, session_id: str, role: str = "agent", *, background: bool = False):
        self.http, self.client_id, self.session_id, self.role = http, client_id, session_id, role
        self.background = background
        self.calls: list[Call] = []

    def _token(self) -> str:
        return jwt.encode({"cid": self.client_id, "sid": self.session_id, "role": self.role}, bank_secret(), ttl=120)

    def request(self, method: str, path: str, *, params: dict | None = None, json: dict | None = None,
                idem: str | None = None):
        rid = str(uuid.uuid4())
        headers = {"Authorization": f"Bearer {self._token()}", "X-Request-ID": rid}
        if self.background:
            headers["X-Demo-Background"] = "1"
        if idem:
            headers["X-Idempotency-Key"] = idem
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        started = time.perf_counter()
        try:
            resp = self.http.request(method, f"/api/v1{path}", params=clean, json=json, headers=headers)
        except httpx.TimeoutException:
            call = Call(method, f"/api/v1{path}", 504, _ms(started), rid, clean, "TIMEOUT")
            self.calls.append(call)
            raise BankV1Error(504, "TIMEOUT", "Банк не ответил вовремя", call=call) from None
        except httpx.HTTPError:
            call = Call(method, f"/api/v1{path}", 503, _ms(started), rid, clean, "NETWORK")
            self.calls.append(call)
            raise BankV1Error(503, "NETWORK", "Нет связи с банком", call=call) from None
        call = Call(method, f"/api/v1{path}", resp.status_code, _ms(started), rid, clean)
        self.calls.append(call)
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400:
            code = data.get("code") or {400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND",
                                        409: "CONFLICT", 422: "UNPROCESSABLE"}.get(resp.status_code, "BANK_ERROR")
            call.code = code
            raise BankV1Error(resp.status_code, code, data.get("message") or "Ошибка банка", data, call)
        return data

    @property
    def last(self) -> Call | None:
        return self.calls[-1] if self.calls else None

    # --- спецификация организаторов --------------------------------------------------
    def client(self) -> dict:
        return self.request("GET", f"/clients/{self.client_id}")

    def balance(self, iban: str) -> dict:
        return self.request("GET", f"/accounts/{iban}/balance")

    def counterparties(self, name: str | None = None, unp: str | None = None) -> list[dict]:
        return self.request("GET", f"/clients/{self.client_id}/counterparties", params={"name": name, "unp": unp})

    def documents(self, **filters) -> list[dict]:
        return self.request("GET", f"/clients/{self.client_id}/documents", params=filters)

    def create_document(self, idem: str, origin: str = "agent") -> dict:
        return self.request("POST", f"/clients/{self.client_id}/documents", idem=idem, json={
            "docType": "PAYDOCBY", "serviceType": "MOBILE_CLIENT", "customerCreatorId": 30700047, "origin": origin})

    def patch_document(self, doc_id: int, attributes: list[dict]) -> dict:
        return self.request("PATCH", f"/clients/{self.client_id}/documents/{doc_id}", json={"attributes": attributes})

    def sign(self, doc_id: int, code: str, idem: str) -> dict:
        return self.request("POST", f"/clients/{self.client_id}/documents/{doc_id}/sign", idem=idem, json={
            "signerId": 30700047, "postClientSignerId": self.client_id, "signType": "DEMO_CONFIRM", "signature": code})

    # --- расширения команды ----------------------------------------------------------
    def document(self, doc_id: int) -> dict:
        return self.request("GET", f"/clients/{self.client_id}/documents/{doc_id}")

    def confirmation(self, doc_id: int) -> dict:
        return self.request("POST", f"/clients/{self.client_id}/documents/{doc_id}/confirmation")

    def revoke(self, doc_id: int) -> dict:
        return self.request("POST", f"/clients/{self.client_id}/documents/{doc_id}/revoke")

    def statement(self, iban: str, date_from: str | None = None, date_to: str | None = None) -> list[dict]:
        return self.request("GET", f"/accounts/{iban}/statement", params={"dateFrom": date_from, "dateTo": date_to})

    def rules(self) -> list[dict]:
        return self.request("GET", f"/clients/{self.client_id}/rules")

    def create_rule(self, body: dict) -> dict:
        return self.request("POST", f"/clients/{self.client_id}/rules", json=body)

    def rule_action(self, rule_id: str, action: str) -> dict:
        return self.request("POST", f"/clients/{self.client_id}/rules/{rule_id}", json={"action": action})


class OperatorBank(BankV1):
    """Служебный доступ оператора демо: сброс, сбои, стоп ИИ, банковский аудит."""

    def __init__(self, http: httpx.Client, session_id: str = "operator"):
        super().__init__(http, 0, session_id, role="operator")

    def clients(self) -> list[dict]:
        return self.request("GET", "/admin/clients")

    def reset(self) -> dict:
        return self.request("POST", "/admin/reset")

    def fail_next(self, status: int, count: int = 1, path: str | None = None) -> dict:
        return self.request("POST", "/admin/fail-next", json={"status": status, "count": count, "path": path})

    def ai_stop(self, stopped: bool) -> dict:
        return self.request("POST", "/admin/ai-stop", params={"stopped": str(stopped).lower()})

    def audit(self, client_id: int | None = None, limit: int = 500) -> dict:
        return self.request("GET", "/admin/audit", params={"clientId": client_id, "limit": limit})


def attrs(doc: dict) -> dict:
    return {a["enumName"]: a["value"] for a in doc.get("attributes", [])}


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
