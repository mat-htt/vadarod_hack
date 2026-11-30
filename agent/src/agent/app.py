"""HTTP API агента для фронта.

Запуск: uv run uvicorn agent.app:create_app --factory --port 8000
Банк: переменная BANK_URL, по умолчанию http://localhost:8001.
"""

import os

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from ipcore.config import Settings, load_settings
from ipcore.money import fmt_byn, money, to_str
from pydantic import BaseModel, Field

from agent import nlp
from agent.catalog import CATALOG
from agent.bank_client import BankAPIError, BankClient
from agent.events import AuditLog, sse
from agent.providers.base import AgentProvider, Runtime
from agent.llm.client import ChatClient
from agent.providers.llm import LLMAgent
from agent.providers.scripted import ScriptedAgent


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    message: str = Field(default="", max_length=2000)
    choice_id: str | None = None


class ConfirmRequest(BaseModel):
    draft_id: str
    token: str


class BankFail(BaseModel):
    code: str = "BANK_UNAVAILABLE"


class AccountPatch(BaseModel):
    tax_regime: str


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _make_provider(settings: Settings, audit: AuditLog, runtime: Runtime) -> AgentProvider:
    """Модель или заглушка — по config/app.toml [llm] и переменным окружения."""
    if settings.llm_provider == "openai":
        if not settings.llm_model:
            raise RuntimeError("LLM_PROVIDER=openai, но не задана модель: LLM_MODEL или [llm] model")
        client = ChatClient(settings.llm_base_url, settings.llm_model, os.environ.get("LLM_API_KEY"))
        return LLMAgent(settings, audit, runtime, client, settings.llm_max_steps)
    return ScriptedAgent(settings, audit, runtime)


def create_app(bank_http: httpx.Client | None = None, settings: Settings | None = None,
               provider: AgentProvider | None = None) -> FastAPI:
    settings = settings or load_settings()
    http = bank_http or httpx.Client(base_url=os.environ.get("BANK_URL", "http://localhost:8001"), timeout=10)
    # Переданный провайдер приносит свои журнал и реестр черновиков — подтверждение должно видеть те же.
    audit = getattr(provider, "audit", None) or AuditLog()
    runtime = getattr(provider, "runtime", None) or Runtime()
    brain = provider or _make_provider(settings, audit, runtime)

    app = FastAPI(title="Агент ассистента ИП", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    app.state.audit, app.state.runtime = audit, runtime

    @app.exception_handler(BankAPIError)
    async def bank_error(_: Request, exc: BankAPIError):
        return _error(exc.code, exc.message, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        return _error("INVALID_REQUEST", "Неверный запрос", 422)

    @app.get("/health")
    def health():
        return {"status": "ok", "provider": brain.name, "model": getattr(getattr(brain, "client", None), "model", None)}

    @app.post("/api/chat")
    def chat(body: ChatRequest):
        session = runtime.session(body.session_id)
        bank = BankClient(http)

        def stream():
            for event in brain.handle(bank, session, body.message, body.choice_id):
                yield sse(event)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/payments/confirm")
    def confirm(body: ConfirmRequest):
        """Вызывается только кнопкой «Подтвердить» в UI."""
        info = runtime.drafts.get(body.draft_id)
        if info is None:
            return _error("TOKEN_INVALID", "Такой черновик агент не готовил", 403)
        result = BankClient(http).confirm(body.draft_id, body.token)
        runtime.drafts.pop(body.draft_id, None)
        n = len(result["payment_ids"])
        word = nlp.plural(n, "платёж", "платежа", "платежей")
        audit.add(f"Пользователь подтвердил {n} {word} на {fmt_byn(result['total'])}", "payment")
        verb = "проведён" if n == 1 else "проведены"
        return {**result, "message": f"Готово: {n} {word} {verb}, на счёте {fmt_byn(result['balance'])}."}

    @app.get("/api/account")
    def account():
        bank = BankClient(http)
        me = bank.account()
        unpaid = bank.invoices("unpaid")
        total = sum((money(i["amount"]) for i in unpaid), money("0"))
        return {
            "name": me["name"], "unp": me["unp"], "iban": me["iban"], "tax_regime": me["tax_regime"],
            "balance": me["balance"], "currency": me["currency"],
            "unpaid": {"count": len(unpaid), "total": to_str(total)},
            "next_tax_due": settings.tax_next_due.isoformat() if settings.tax_next_due else None,
        }

    @app.patch("/api/account")
    def patch_account(body: AccountPatch):
        BankClient(http).set_tax_regime(body.tax_regime)
        audit.add(f"Налоговый режим изменён: {body.tax_regime}", "user")
        return account()

    @app.get("/api/audit")
    def get_audit():
        return audit.list()

    @app.get("/api/dev/scenarios")
    def dev_scenarios():
        """Dev-вкладка: всё, что умеет агент, и что запланировано."""
        return {"provider": brain.name, "model": getattr(getattr(brain, "client", None), "model", None),
                "groups": CATALOG}

    @app.post("/api/dev/bank-fail")
    def dev_bank_fail(body: BankFail):
        BankClient(http).fail_next(body.code)
        audit.add(f"Dev: следующий запрос к банку вернёт {body.code}", "user")
        return {"status": "ok", "code": body.code}

    @app.post("/api/demo/reset")
    def reset():
        BankClient(http).reset()
        runtime.clear()
        audit.clear()
        return {"status": "ok"}

    return app
