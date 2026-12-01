"""Mock-банк: HTTP API для агента.

Запуск: uv run uvicorn bank.main:create_app --factory --port 8001
База: переменная BANK_DB, по умолчанию bank/data/bank.db.
"""

import os
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from ipcore.config import Settings, load_settings
from pydantic import BaseModel, Field

from bank.errors import STATUS, BankError
from bank.store import Bank
from bank.v1 import V1Bank
from bank.v1_api import install as install_v1

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "bank.db"
NO_FAIL_PREFIXES = ("/admin", "/docs", "/openapi.json", "/health")


class PaymentItem(BaseModel):
    counterparty_id: str | None = Field(default=None, description="получатель из справочника")
    erip_service_id: str | None = Field(default=None, description="или услуга ЕРИП вместо получателя")
    amount: Any = Field(description='Сумма строкой, например "1500.00"')
    purpose: str = Field(default="", max_length=200)
    invoice_id: str | None = None


class PrepareRequest(BaseModel):
    items: list[PaymentItem]
    idempotency_key: str = Field(min_length=1, max_length=100)


class ConfirmRequest(BaseModel):
    draft_id: str
    token: str


class AccountPatch(BaseModel):
    tax_regime: Literal["single", "income", "usn"]


class FailNext(BaseModel):
    code: Literal[tuple(STATUS)] = "BANK_UNAVAILABLE"  # type: ignore[valid-type]


def create_app(db_path: Path | str | None = None, settings: Settings | None = None) -> FastAPI:
    bank = Bank(db_path or os.environ.get("BANK_DB", DEFAULT_DB), settings or load_settings())
    app = FastAPI(title="Mock-банк ИП", version="0.1.0",
                  description="Имитация банковского API для ассистента ИП. Все данные вымышлены.")
    app.state.bank = bank
    app.state.v1 = V1Bank(bank._db, bank._lock, bank.settings)
    install_v1(app, app.state.v1)

    @app.exception_handler(BankError)
    async def bank_error(_: Request, exc: BankError):
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        err = BankError("INVALID_REQUEST", f"Неверный запрос: {where} — {first.get('msg', '')}".strip())
        return JSONResponse(err.body(), status_code=err.status)

    @app.middleware("http")
    async def injected_failure(request: Request, call_next):
        if bank.fail_next and not request.url.path.startswith(NO_FAIL_PREFIXES + ("/api/v1",)):
            err = BankError(bank.fail_next)
            bank.fail_next = None
            return JSONResponse(err.body(), status_code=err.status)
        return await call_next(request)

    @app.get("/health", tags=["служебное"])
    def health():
        return {"status": "ok"}

    @app.get("/accounts/me", tags=["счёт"])
    def account():
        return bank.account()

    @app.patch("/accounts/me", tags=["счёт"])
    def patch_account(body: AccountPatch):
        return bank.set_tax_regime(body.tax_regime)

    @app.get("/accounts/me/balance", tags=["счёт"])
    def balance():
        return {"available": bank.account()["balance"], "currency": "BYN"}

    @app.get("/transactions", tags=["выписка"])
    def transactions(date_from: str | None = None, date_to: str | None = None,
                     direction: Literal["in", "out"] | None = None,
                     counterparty_id: str | None = None, category: str | None = None):
        return bank.transactions(date_from, date_to, direction, counterparty_id, category)

    @app.get("/counterparties", tags=["контрагенты"])
    def counterparties(q: str | None = None):
        return bank.counterparties(q)

    @app.get("/counterparties/{cp_id}", tags=["контрагенты"])
    def counterparty(cp_id: str):
        return bank.counterparty(cp_id)

    @app.get("/invoices", tags=["счета к оплате"])
    def invoices(status: Literal["unpaid", "paid", "all"] = "unpaid"):
        return bank.invoices(status)

    @app.get("/erip/services", tags=["ЕРИП"])
    def erip_services(q: str | None = None):
        return bank.erip_services(q)

    @app.get("/erip/services/{service_id}", tags=["ЕРИП"])
    def erip_service(service_id: str):
        return bank.erip_service(service_id)

    @app.post("/payments/prepare", tags=["платежи"])
    def prepare(body: PrepareRequest):
        return bank.prepare([i.model_dump() for i in body.items], body.idempotency_key)

    @app.post("/payments/confirm", tags=["платежи"])
    def confirm(body: ConfirmRequest):
        return bank.confirm(body.draft_id, body.token)

    @app.post("/admin/reset", tags=["демо"])
    def reset():
        bank.reset()
        return {"status": "ok"}

    @app.post("/admin/fail-next", tags=["демо"])
    def fail_next(body: FailNext):
        bank.fail_next = body.code
        return {"status": "ok", "code": body.code}

    return app

