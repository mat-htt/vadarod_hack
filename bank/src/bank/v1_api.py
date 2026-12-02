"""HTTP-маршруты /api/v1 по спецификации организаторов.

Каждый запрос: Authorization: Bearer <JWT> (claim cid — один клиент, role — agent|operator)
и X-Request-ID (UUID). Ошибки — в формате спецификации {timestamp, status, error, message, path}.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse
from ipcore import jwt
from pydantic import BaseModel, Field

from bank.v1 import V1Bank, V1Error

DEV_SECRET = "dev-only-secret-change-me"


def jwt_secret() -> str:
    return os.environ.get("BANK_JWT_SECRET") or DEV_SECRET


class Attr(BaseModel):
    enumName: str
    value: Any = None


class PatchBody(BaseModel):
    isFavorite: bool | None = None
    attributes: list[Attr]


class CreateBody(BaseModel):
    docType: str
    serviceType: str
    customerCreatorId: int
    origin: str | None = Field(default=None, description="расширение: user | agent | rule")


class SignBody(BaseModel):
    signerId: int
    postClientSignerId: int | None = None
    signType: str
    signature: str
    certificateSerial: str | None = None


class RuleBody(BaseModel):
    dependsOn: str | None = None
    counterpartyId: str
    amount: str
    purpose: str = Field(max_length=200)
    interval: str
    startDate: str
    account: str | None = None


class RuleAction(BaseModel):
    action: str


class FailBody(BaseModel):
    status: int = 500
    count: int = 1
    path: str | None = None


def build_router(bank: V1Bank) -> APIRouter:
    r = APIRouter(prefix="/api/v1")

    def auth(request: Request, client_id: int | None = None, operator: bool = False) -> dict:
        rid = request.headers.get("X-Request-ID")
        try:
            uuid.UUID(str(rid))
        except ValueError:
            raise V1Error(400, "REQUEST_ID_REQUIRED", "Отсутствует или неверен заголовок X-Request-ID (UUID)") from None
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise V1Error(401, "UNAUTHORIZED", "В запросе отсутствует токен авторизации")
        try:
            claims = jwt.decode(header[7:], jwt_secret())
        except jwt.JWTError as exc:
            raise V1Error(401, "UNAUTHORIZED", f"Токен невалиден: {exc}") from None
        if operator and claims.get("role") != "operator":
            raise V1Error(403, "FORBIDDEN", "Нужны права оператора демо")
        if client_id is not None and claims.get("role") != "operator" and claims.get("cid") != client_id:
            raise V1Error(403, "FORBIDDEN", "Недостаточно прав доступа к данным этого клиента")
        bank.tick()
        return {"rid": rid, "sid": claims.get("sid"), "claims": claims}

    @r.get("/clients/{client_id}", tags=["Клиенты"])
    def get_client(client_id: int, request: Request):
        auth(request, client_id)
        return bank.client(client_id)

    @r.get("/accounts/{account_number}/balance", tags=["Баланс"])
    def get_balance(account_number: str, request: Request):
        ctx = auth(request)
        cid = ctx["claims"].get("cid") if ctx["claims"].get("role") != "operator" else None
        return bank.balance(account_number, cid)

    @r.get("/accounts/{account_number}/statement", tags=["расширение"])
    def get_statement(account_number: str, request: Request, dateFrom: str | None = None, dateTo: str | None = None):
        ctx = auth(request)
        return bank.statement(account_number, ctx["claims"].get("cid"), dateFrom, dateTo)

    @r.get("/clients/{client_id}/counterparties", tags=["Контрагенты"])
    def get_counterparties(client_id: int, request: Request, unp: str | None = None, name: str | None = None):
        auth(request, client_id)
        return bank.counterparties(client_id, unp, name)

    @r.get("/clients/{client_id}/documents", tags=["Документы"])
    def get_documents(client_id: int, request: Request, docType: str | None = None, statusId: int | None = None,
                      dateFrom: str | None = None, dateTo: str | None = None, isFavorite: bool | None = None,
                      limit: int = Query(20), offset: int = Query(0),
                      counterpartyId: str | None = None, q: str | None = None, amount: str | None = None,
                      account: str | None = None):
        auth(request, client_id)
        return bank.documents(client_id, docType, statusId, dateFrom, dateTo, isFavorite, limit, offset,
                              counterpartyId, q, amount, account)

    @r.get("/clients/{client_id}/documents/{doc_id}", tags=["расширение"])
    def get_document(client_id: int, doc_id: int, request: Request):
        auth(request, client_id)
        return bank.document(client_id, doc_id)

    @r.post("/clients/{client_id}/documents", tags=["Создание документов"], status_code=201)
    def create_document(client_id: int, body: CreateBody, request: Request,
                        x_idempotency_key: str | None = Header(default=None)):
        ctx = auth(request, client_id)
        status, data = bank.create_document(client_id, body.model_dump(), x_idempotency_key, ctx["rid"])
        return JSONResponse(data, status_code=status,
                            headers={"Location": f"/api/v1/clients/{client_id}/documents/{data['id']}",
                                     "X-Request-ID": ctx["rid"]})

    @r.patch("/clients/{client_id}/documents/{doc_id}", tags=["Создание документов"])
    def patch_document(client_id: int, doc_id: int, body: PatchBody, request: Request):
        ctx = auth(request, client_id)
        return bank.patch_document(client_id, doc_id, body.model_dump(), ctx["rid"])

    @r.post("/clients/{client_id}/documents/{doc_id}/confirmation", tags=["расширение"])
    def confirmation(client_id: int, doc_id: int, request: Request):
        ctx = auth(request, client_id)
        return bank.issue_confirmation(client_id, doc_id, ctx["sid"] or "", ctx["rid"])

    @r.post("/clients/{client_id}/documents/{doc_id}/sign", tags=["Создание документов"])
    def sign(client_id: int, doc_id: int, body: SignBody, request: Request,
             x_idempotency_key: str | None = Header(default=None)):
        ctx = auth(request, client_id)
        status, data = bank.sign(client_id, doc_id, body.model_dump(), x_idempotency_key, ctx["sid"] or "", ctx["rid"])
        return JSONResponse(data, status_code=status)

    @r.post("/clients/{client_id}/documents/{doc_id}/revoke", tags=["расширение"])
    def revoke(client_id: int, doc_id: int, request: Request):
        ctx = auth(request, client_id)
        return bank.revoke(client_id, doc_id, ctx["rid"])

    @r.get("/clients/{client_id}/rules", tags=["расширение"])
    def rules(client_id: int, request: Request):
        auth(request, client_id)
        return bank.rules(client_id)

    @r.post("/clients/{client_id}/rules", tags=["расширение"], status_code=201)
    def create_rule(client_id: int, body: RuleBody, request: Request):
        ctx = auth(request, client_id)
        return bank.create_rule(client_id, body.model_dump(), ctx["rid"])

    @r.post("/clients/{client_id}/rules/{rule_id}", tags=["расширение"])
    def update_rule(client_id: int, rule_id: str, body: RuleAction, request: Request):
        ctx = auth(request, client_id)
        return bank.update_rule(client_id, rule_id, body.action, ctx["rid"])

    # --- оператор демо ------------------------------------------------------------
    @r.get("/admin/clients", tags=["оператор"])
    def admin_clients(request: Request):
        auth(request, operator=True)
        return bank.clients()

    @r.get("/admin/audit", tags=["оператор"])
    def admin_audit(request: Request, clientId: int | None = None, limit: int = 500):
        auth(request, operator=True)
        return {"chainValid": bank.verify_audit_chain(), "items": bank.audit_rows(clientId, limit)}

    @r.post("/admin/reset", tags=["оператор"])
    def admin_reset(request: Request):
        auth(request, operator=True)
        bank.reset()
        return {"status": "ok"}

    @r.post("/admin/fail-next", tags=["оператор"])
    def admin_fail(body: FailBody, request: Request):
        auth(request, operator=True)
        if body.status not in (500, 502, 504):
            raise V1Error(400, "INVALID_REQUEST", "status: 500, 502 или 504")
        bank.fail_next = {"status": body.status, "count": max(1, min(body.count, 5)), "path": body.path}
        return {"status": "ok", **bank.fail_next}

    @r.post("/admin/ai-stop", tags=["оператор"])
    def admin_ai_stop(request: Request, stopped: bool = True):
        auth(request, operator=True)
        bank.ai_stopped = stopped
        return {"aiStopped": bank.ai_stopped}

    return r


FAIL_TEXT = {500: ("BANK_INTERNAL_ERROR", "Внутренняя ошибка сервиса ДБО"),
             502: ("ABS_UNAVAILABLE", "АБС недоступна или вернула некорректный ответ"),
             504: ("ABS_TIMEOUT", "Превышено время ожидания ответа от АБС")}


def install(app, bank: V1Bank) -> None:
    app.include_router(build_router(bank))

    @app.exception_handler(V1Error)
    async def v1_error(request: Request, exc: V1Error):
        return JSONResponse(exc.body(request.url.path, request.headers.get("X-Request-ID")), status_code=exc.status)

    @app.middleware("http")
    async def v1_failure(request: Request, call_next):
        fail = bank.fail_next
        path = request.url.path
        if fail and not request.headers.get("X-Demo-Background") and path.startswith("/api/v1/") and not path.startswith("/api/v1/admin") and \
                (not fail.get("path") or fail["path"] in path):
            fail["count"] -= 1
            if fail["count"] <= 0:
                bank.fail_next = None
            code, message = FAIL_TEXT[fail["status"]]
            err = V1Error(fail["status"], code, message)
            return JSONResponse(err.body(path, request.headers.get("X-Request-ID")), status_code=fail["status"])
        return await call_next(request)
