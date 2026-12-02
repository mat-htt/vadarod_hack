"""HTTP API агента SOL-6.2 (бизнес-банк + агент-композитор).

Запуск: uv run uvicorn agent.server:create_app --factory --port 8000
Банк: BANK_URL (по умолчанию http://localhost:8001). Оператор: заголовок X-Operator-Token = OPERATOR_TOKEN.

Сессия — HttpOnly-cookie `sol62_sid` (SameSite=Strict). Клиент банка привязан к сессии на сервере:
браузер не может прислать чужой client_id в запросе к данным — только сменить сессию через /api/session.
Подтверждение платежа — только POST /api/payments/confirm (кнопка). В чате «да» денег не двигает.
"""

from __future__ import annotations

import hmac
from decimal import Decimal
import json
import os
from datetime import datetime, date

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from ipcore.config import Settings, load_settings
from pydantic import BaseModel, Field, SecretStr

from agent import nlu
from agent.composer import STATUS_NAMES, Composer, payment_fingerprint
from agent.store import AgentStore, mask
from agent.v1client import BankV1, BankV1Error, OperatorBank, attrs

COOKIE = "sol62_sid"
LOCALES = {"ru": "ru-BY", "be": "be-BY", "en": "en"}
VERSION = "sol62-1.0"


class SessionBody(BaseModel):
    client_id: int | None = None
    locale: str | None = Field(default=None, pattern="^(ru|be|en)$")


class ChatBody(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=40)
    message: str = Field(default="", max_length=2000)
    choice_id: str | None = Field(default=None, max_length=120)
    locale: str | None = Field(default=None, pattern="^(ru|be|en)$")


class ConfirmBody(BaseModel):
    conversation_id: str = Field(max_length=40)
    document_id: int
    version: int
    sms_code: str = Field(default="", pattern=r"^(?:[0-9]{6})?$")
    document_hash: str = Field(default="", max_length=128)
    locale: str | None = Field(default=None, pattern="^(ru|be|en)$")


class TemplateBody(BaseModel):
    document_id: int
    name: str | None = Field(default=None, max_length=80)


class RuleBody(BaseModel):
    action: str = Field(pattern="^(activate|pause|delete)$")


class NewRule(BaseModel):
    counterpartyId: str
    amount: str = Field(max_length=32)
    purpose: str = Field(min_length=1, max_length=200)
    interval: str = Field(pattern="^(weekly|monthly)$")
    startDate: date
    dependsOn: str | None = None


class FailBody(BaseModel):
    status: int = 500
    count: int = 1
    path: str | None = None


class ProfileBody(BaseModel):
    api_key: SecretStr | None = None
    profile: str = Field(pattern="^(scripted|ollama|openai_compatible)$")
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=120)
    allow_public: bool = False


def _err(status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, **extra}}, status_code=status)


def create_app(bank_http: httpx.Client | None = None, settings: Settings | None = None,
               store: AgentStore | None = None) -> FastAPI:
    settings = settings or load_settings()
    http = bank_http or httpx.Client(base_url=os.environ.get("BANK_URL", "http://localhost:8001"), timeout=10)
    store = store or AgentStore()
    operator_token = os.environ.get("OPERATOR_TOKEN") or ""
    secure_cookie = os.environ.get("COOKIE_SECURE", "0") == "1"

    model_keys: dict[tuple[str,str],str] = {}

    def composer() -> Composer:
        try:
            parser = nlu.make_parser(store, model_keys)
        except (nlu.ModelBlocked, ValueError):
            parser = None
        return Composer(http, store, settings, nlu=parser)

    app = FastAPI(title="SOL-6.2 · агент бизнес-банка", version=VERSION, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.store = store

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, exc: RequestValidationError):
        return _err(422, "INVALID_REQUEST", "Неверный запрос", fields=[".".join(map(str, e["loc"])) for e in exc.errors()][:5])

    @app.exception_handler(BankV1Error)
    async def bank_error(_: Request, exc: BankV1Error):
        status = 503 if exc.unavailable else exc.status
        return _err(status, "BANK_UNAVAILABLE" if exc.unavailable else exc.code, exc.message,
                    request_id=exc.call.request_id if exc.call else None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("Cache-Control", "no-store")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        return resp

    # --- сессия ---------------------------------------------------------------------------
    def default_client() -> int:
        try:
            return int(os.environ.get("DEFAULT_CLIENT_ID", "2000000020"))
        except ValueError:
            return 2000000020

    def get_session(request: Request) -> dict | None:
        return store.session(request.cookies.get(COOKIE))

    def need_session(request: Request) -> dict:
        s = get_session(request)
        if not s:
            raise _NoSession()
        return s

    class _NoSession(Exception):
        pass

    @app.exception_handler(_NoSession)
    async def no_session(_: Request, __: _NoSession):
        return _err(401, "NO_SESSION", "Сессия не найдена: обновите страницу")

    def bank_for(s: dict) -> BankV1:
        return BankV1(http, s["client_id"], s["id"], background=True)

    def client_ids() -> list[dict]:
        return OperatorBank(http).clients()

    def set_cookie(resp, sid: str):
        resp.set_cookie(COOKIE, sid, httponly=True, samesite="strict", secure=secure_cookie, max_age=7 * 24 * 3600, path="/")
        return resp

    def session_view(s: dict) -> dict:
        return {"client_id": s["client_id"], "locale": s["locale"], "lang_tag": LOCALES.get(s["locale"], "ru-BY")}

    @app.get("/api/session")
    def get_session_route(request: Request):
        s = get_session(request)
        if s:
            return session_view(s)
        sid = store.create_session(default_client(), "ru")
        return set_cookie(JSONResponse(session_view(store.session(sid))), sid)

    @app.post("/api/session")
    def post_session(body: SessionBody, request: Request):
        s = get_session(request)
        if body.client_id is not None:
            if body.client_id not in {c["Id"] for c in client_ids()}:
                return _err(404, "CLIENT_NOT_FOUND", "Нет такого демо-клиента")
            # смена клиента = новая сессия: чаты, черновики и коды подтверждения прежнего клиента недоступны
            sid = store.create_session(body.client_id, body.locale or (s["locale"] if s else "ru"))
            store.log("session", "switch_client", session=sid, client_id=body.client_id)
            return set_cookie(JSONResponse(session_view(store.session(sid))), sid)
        if not s:
            sid = store.create_session(default_client(), body.locale or "ru")
            return set_cookie(JSONResponse(session_view(store.session(sid))), sid)
        if body.locale:
            store.update_session(s["id"], locale=body.locale)
        return session_view(store.session(s["id"]))

    @app.get("/api/clients")
    def clients():
        out = []
        for c in client_ids():
            out.append({"id": c["Id"], "name": c.get("name"), "unp": c.get("unp"),
                        "type": (c.get("type") or {}).get("nameShort"), "accounts": len(c.get("accounts") or [])})
        return out

    # --- данные для экранов приложения (не через модель) ----------------------------------------
    @app.get("/api/overview")
    def overview(request: Request):
        s = need_session(request)
        bank = bank_for(s)
        client = bank.client()
        accounts = []
        for iban in client.get("accounts") or []:
            try:
                bal = bank.balance(iban)
            except BankV1Error as exc:
                if exc.unavailable:
                    raise
                bal = {"error": exc.code}
            accounts.append({"iban": iban, **bal})
        docs = bank.documents()
        to_sign = [d for d in docs if d["status"]["id"] in (17000, 17010, 17015)]
        in_progress = [d for d in docs if d["status"]["id"] == 17020]
        return {"client": {"id": client["Id"], "name": client.get("name"), "unp": client.get("unp"),
                           "type": (client.get("type") or {}).get("nameShort"), "bank": (client.get("branch") or {}).get("nameBic"),
                           "address": (client.get("lawAddress") or {}).get("address", "").strip(),
                           "chief": (client.get("contacts") or {}).get("chiefName")},
                "accounts": accounts, "to_sign": [doc_brief(d) for d in to_sign[:10]],
                "in_progress": [doc_brief(d) for d in in_progress[:10]],
                "recent": [doc_brief(d) for d in docs[:12]], "today": date.today().isoformat()}

    def doc_brief(d: dict) -> dict:
        a = attrs(d)
        return {"id": d["id"], "number": a.get("COMMON_COLUMNS_DOC_NUMBER"), "date": a.get("COMMON_COLUMNS_DOC_DATE"),
                "amount": a.get("COMMON_COLUMNS_AMOUNT"), "currency": a.get("COMMON_COLUMNS_CURRENCY") or "BYN",
                "payee": a.get("COMMON_COLUMNS_CONTRAGENT"), "payee_unp": a.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"),
                "payee_account": a.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT"), "purpose": a.get("PAYMENT_PURPOSE"),
                "account": a.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT"), "status": d["status"], "origin": d.get("origin"),
                "stage": d.get("stage"), "favorite": d.get("isFavorite"), "version": d.get("version"),
                "rule_id": d.get("ruleId"), "updated": d.get("updatedAt"), "execute_at": d.get("executeAt")}

    @app.get("/api/documents")
    def documents(request: Request, statusId: int | None = None, q: str | None = None, dateFrom: str | None = None,
                  dateTo: str | None = None):
        s = need_session(request)
        docs = bank_for(s).documents(statusId=statusId, q=q, dateFrom=dateFrom, dateTo=dateTo)
        return [doc_brief(d) for d in docs]

    @app.get("/api/documents/{doc_id}")
    def document(doc_id: int, request: Request):
        s = need_session(request)
        d = bank_for(s).document(doc_id)
        return {**doc_brief(d), "attributes": d.get("attributes"), "history": d.get("history"),
                "status_names": STATUS_NAMES.get(s["locale"], STATUS_NAMES["ru"])}

    @app.post("/api/documents/{doc_id}/revoke")
    def revoke(doc_id: int, request: Request):
        s = need_session(request)
        d = bank_for(s).revoke(doc_id)
        store.log("user", "revoke_document", session=s["id"], client_id=s["client_id"], data={"document": doc_id})
        return doc_brief(d)

    @app.post("/api/documents/{doc_id}/prepare-confirm")
    def prepare_confirm(doc_id: int, request: Request):
        """Подписать существующий черновик из «Документов»: та же карточка и тот же обработчик кнопки, что и в чате."""
        s = need_session(request)
        bank = bank_for(s)
        d = bank.document(doc_id)
        if d["status"]["id"] not in (17000, 17010):
            return _err(409, "NOT_SIGNABLE", "Этот документ уже нельзя подписать")
        a = attrs(d)
        acc = a.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
        bal = bank.balance(acc) if acc else {"balance": "0.00"}
        ch = bank.confirmation(doc_id)
        conv = store.create_conversation(s["id"], s["client_id"], f"№{a.get('COMMON_COLUMNS_DOC_NUMBER')}")
        store.put_confirmation(doc_id, ch["version"], ch["documentHash"], ch["code"], s["id"], conv["id"], "documents",
                               s["client_id"], ch["expiresAt"])
        store.log("decision", "draft_prepared", conv_id=conv["id"], session=s["id"], client_id=s["client_id"],
                  data={"document": doc_id, "version": ch["version"], "channel": "documents"})
        amount = Decimal(a.get("COMMON_COLUMNS_AMOUNT") or "0")
        return {"conversation_id": conv["id"], "document_id": doc_id, "number": a.get("COMMON_COLUMNS_DOC_NUMBER"),
                "version": ch["version"], "document_hash": ch["documentHash"], "expires_at": ch["expiresAt"],
                "payer": {"account": acc, "currency": "BYN"},
                "payee": {"name": a.get("COMMON_COLUMNS_CONTRAGENT"), "unp": a.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"),
                          "account": a.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT"), "bank": a.get("CONTRAGENT_BANK_NAME"),
                          "bic": a.get("COMMON_COLUMNS_CONTRAGENT_BANK_BIC")},
                "amount": f"{amount:.2f}", "currency": "BYN", "purpose": a.get("PAYMENT_PURPOSE"),
                "balance_now": bal.get("balance"), "balance_after": f"{Decimal(bal.get('balance') or '0') - amount:.2f}",
                "checks": [], "warnings": [], "status": "awaiting_confirmation"}

    @app.get("/api/statement")
    def statement(request: Request, account: str, dateFrom: str | None = None, dateTo: str | None = None):
        s = need_session(request)
        return bank_for(s).statement(account, dateFrom, dateTo)

    @app.get("/api/counterparties")
    def counterparties(request: Request, name: str | None = None):
        s = need_session(request)
        return bank_for(s).counterparties(name=name)

    @app.post("/api/rules", status_code=201)
    def create_rule(body: NewRule, request: Request):
        session = need_session(request)
        rule = bank_for(session).create_rule(body.model_dump(mode="json"))
        store.log("user", "rule_prepared", session=session["id"], client_id=session["client_id"], data={"rule":rule["id"]})
        return rule

    @app.get("/api/templates")
    def templates(request: Request):
        session = need_session(request)
        return store.payment_templates(session["client_id"])

    @app.post("/api/templates", status_code=201)
    def save_template(body: TemplateBody, request: Request):
        session = need_session(request)
        client_id = session["client_id"]
        doc = bank_for(session).document(body.document_id)
        if doc["status"]["id"] not in (17020, 17041):
            return _err(409, "TEMPLATE_SOURCE", "Выберите принятый банком или исполненный платёж")
        fields = attrs(doc)
        payee = fields["COMMON_COLUMNS_CONTRAGENT"]
        purpose = fields["PAYMENT_PURPOSE"]
        name = (body.name or "").strip() or str(purpose or payee)[:80]
        template = store.save_payment_template(client_id, doc["id"], payment_fingerprint(doc), name, payee,
                                               fields["COMMON_COLUMNS_AMOUNT"], purpose)
        store.log("user", "template_saved", session=session["id"], client_id=client_id,
                  data={"template": template["id"], "document": doc["id"]})
        return template

    @app.delete("/api/templates/{template_id}")
    def delete_template(template_id: str, request: Request):
        session = need_session(request)
        store.delete_payment_template(session["client_id"], template_id)
        store.log("user", "template_removed", session=session["id"], client_id=session["client_id"],
                  data={"template": template_id})
        return {"ok": True}

    @app.get("/api/rules")
    def rules(request: Request):
        s = need_session(request)
        return bank_for(s).rules()

    @app.post("/api/rules/{rule_id}")
    def rule_action(rule_id: str, body: RuleBody, request: Request):
        """Включение правила — тоже явное действие пользователя кнопкой."""
        s = need_session(request)
        result = bank_for(s).rule_action(rule_id, body.action)
        store.log("user", f"rule_{body.action}", session=s["id"], client_id=s["client_id"], data={"rule": rule_id})
        return result

    # --- чаты ---------------------------------------------------------------------------------
    @app.get("/api/conversations")
    def conversations(request: Request):
        s = need_session(request)
        return store.conversations(s["id"], s["client_id"])

    @app.post("/api/conversations")
    def new_conversation(request: Request):
        s = need_session(request)
        return store.create_conversation(s["id"], s["client_id"])

    @app.get("/api/conversations/{conv_id}")
    def get_conversation(conv_id: str, request: Request):
        s = need_session(request)
        conv = store.conversation(conv_id, s["id"])
        if not conv:
            return _err(404, "NOT_FOUND", "Чат не найден")
        composer().expire_sweep(s, conv, s["locale"])
        conv = store.conversation(conv_id, s["id"])
        return {"id": conv["id"], "title": conv["title"], "state": conv["state"], "events": store.events(conv_id)}

    @app.get("/api/explanations/{run_id}")
    def explanation(run_id: str, request: Request):
        s = need_session(request)
        exp = store.run_explanation(run_id)
        if not exp:
            return _err(404, "NOT_FOUND", "Объяснение не найдено")
        rows = store._q("SELECT c.session_id FROM runs r JOIN conversations c ON c.id = r.conv_id WHERE r.id = ?", (run_id,))
        if not rows or rows[0]["session_id"] != s["id"]:
            return _err(404, "NOT_FOUND", "Объяснение не найдено")
        return exp

    @app.post("/api/chat")
    def chat(body: ChatBody, request: Request):
        s = need_session(request)
        locale = body.locale or s["locale"]
        if body.locale and body.locale != s["locale"]:
            store.update_session(s["id"], locale=body.locale)
        conv = store.conversation(body.conversation_id, s["id"]) if body.conversation_id else None
        if conv is None:
            conv = store.create_conversation(s["id"], s["client_id"])
        if not body.message.strip() and not body.choice_id:
            return _err(422, "EMPTY_MESSAGE", "Пустое сообщение")
        comp = composer()
        comp.expire_sweep(s, conv, locale)
        conv = store.conversation(conv["id"], s["id"])

        def stream():
            for event in comp.handle(s, conv, body.message or "", body.choice_id, locale):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Conversation-ID": conv["id"]})

    # --- подтверждение кнопкой ------------------------------------------------------------------
    def _conv_or_404(s: dict, conv_id: str):
        conv = store.conversation(conv_id, s["id"])
        if not conv:
            raise _NotFound()
        return conv

    class _NotFound(Exception):
        pass

    @app.exception_handler(_NotFound)
    async def not_found(_: Request, __: _NotFound):
        return _err(404, "NOT_FOUND", "Чат не найден")

    def demo_code(rec):
        digest = hmac.digest(rec["code"].encode(), b"sol62-demo-sms", "sha256")
        return f"{int.from_bytes(digest[:4], 'big') % 1000000:06d}"

    @app.post("/api/payments/demo-sms")
    def demo_sms(body: ConfirmBody, request: Request):
        session = need_session(request)
        conv = _conv_or_404(session, body.conversation_id)
        rec = store.confirmation(body.document_id, body.version)
        if not rec or rec["session_id"] != session["id"] or rec["conv_id"] != conv["id"] or rec["doc_hash"] != body.document_hash:
            return _err(404, "NOT_FOUND", "Карточка не найдена")
        expiry = datetime.fromisoformat(rec["expires"])
        if rec["state"] != "awaiting" or datetime.now(expiry.tzinfo) >= expiry:
            return _err(409, "CARD_CLOSED", "Карточка закрыта")
        return JSONResponse({"code": demo_code(rec)}, headers={"Cache-Control": "no-store"})

    @app.post("/api/payments/confirm")
    def confirm(body: ConfirmBody, request: Request):
        s = need_session(request)
        conv = _conv_or_404(s, body.conversation_id)
        rec = store.confirmation(body.document_id, body.version)
        if rec and (rec["session_id"] != s["id"] or rec["conv_id"] != conv["id"]):
            return _err(403, "FORBIDDEN", "Карточка принадлежит другому диалогу")
        if rec and rec["state"] == "awaiting" and rec["doc_hash"] == body.document_hash:
            if not hmac.compare_digest(demo_code(rec), body.sms_code):
                return _err(422, "SMS_CODE", "Введите шесть цифр из демо-сообщения")
        r = composer().confirm(s, conv, body.document_id, body.version, body.document_hash, body.locale or s["locale"])
        if not r["ok"]:
            return _err(r["status"], r["code"], r["message"], retry=r.get("retry", False))
        return r

    @app.post("/api/payments/cancel")
    def cancel(body: ConfirmBody, request: Request):
        s = need_session(request)
        conv = _conv_or_404(s, body.conversation_id)
        r = composer().cancel(s, conv, body.document_id, body.version, body.locale or s["locale"])
        if not r["ok"]:
            return _err(r["status"], r["code"], r["message"])
        return r

    # --- журнал ---------------------------------------------------------------------------------
    @app.get("/api/audit")
    def audit(request: Request, conversation_id: str | None = None):
        s = need_session(request)
        return store.audit(client_id=s["client_id"], conv_id=conversation_id, limit=200)

    @app.get("/api/audit/export")
    def audit_export(request: Request):
        s = need_session(request)
        rows = store.audit(client_id=s["client_id"], limit=2000)
        text = "\n".join(mask(json.dumps(r, ensure_ascii=False)) for r in reversed(rows)) + "\n"
        return PlainTextResponse(text, media_type="application/x-ndjson",
                                 headers={"Content-Disposition": 'attachment; filename="sol62-audit.jsonl"'})

    @app.get("/api/meta")
    def meta():
        cfg = store.setting("model_profile") or {"profile": os.environ.get("NLU_PROFILE", "scripted")}
        return {"version": VERSION, "provider": cfg.get("profile"), "model": cfg.get("model"),
                "ai_stopped": store.setting("ai_stopped", False), "locales": LOCALES,
                "demo": True, "confirmation": "DEMO_CONFIRM · код из демо-сообщения",
                "limits": {"daily": str(settings.daily_limit), "anomaly": str(settings.anomaly_threshold)},
                "abs_delay_seconds": settings.abs_delay_seconds}

    @app.get("/health")
    @app.get("/api/health")
    def health():
        try:
            bank = http.get("/health", timeout=3).json()
        except (httpx.HTTPError, ValueError):
            return JSONResponse({"status": "degraded", "bank": "unavailable"}, status_code=503)
        return {"status": "ok", "bank": bank.get("status"), "version": VERSION}

    # --- оператор демо (отдельный токен) ------------------------------------------------------
    def check_operator(token: str | None) -> JSONResponse | None:
        if not operator_token:
            return _err(403, "OPERATOR_DISABLED", "Операторский доступ выключен: задайте OPERATOR_TOKEN")
        if not token or not hmac.compare_digest(token, operator_token):
            return _err(401, "OPERATOR_UNAUTHORIZED", "Неверный токен оператора")
        return None

    @app.get("/api/operator/status")
    def op_status(x_operator_token: str | None = Header(default=None)):
        if (e := check_operator(x_operator_token)):
            return e
        try:
            parser = nlu.make_parser(store, model_keys)
            model = nlu.probe(parser)
        except (nlu.ModelBlocked, ValueError) as exc:
            model = {"ok": False, "error": str(exc)}
        return {"profile": store.setting("model_profile") or {"profile": "scripted"}, "model": model,
                "ai_stopped": store.setting("ai_stopped", False), "profiles": nlu.PROFILES}

    @app.post("/api/operator/reset")
    def op_reset(x_operator_token: str | None = Header(default=None)):
        if (e := check_operator(x_operator_token)):
            return e
        OperatorBank(http).reset()
        store.reset()
        store.log("operator", "reset")
        return {"status": "ok"}

    @app.post("/api/operator/fail-next")
    def op_fail(body: FailBody, x_operator_token: str | None = Header(default=None)):
        if (e := check_operator(x_operator_token)):
            return e
        r = OperatorBank(http).fail_next(body.status, body.count, body.path)
        store.log("operator", "fail_next", status=body.status, data={"count": body.count, "path": body.path})
        return r

    @app.post("/api/operator/ai-stop")
    def op_ai_stop(stopped: bool = True, x_operator_token: str | None = Header(default=None)):
        if (e := check_operator(x_operator_token)):
            return e
        store.set_setting("ai_stopped", stopped)
        OperatorBank(http).ai_stop(stopped)
        store.log("operator", "ai_stop", result=str(stopped))
        return {"ai_stopped": stopped}

    @app.post("/api/operator/model")
    def op_model(body: ProfileBody, x_operator_token: str | None = Header(default=None)):
        if (e := check_operator(x_operator_token)):
            return e
        cfg = body.model_dump(exclude={"api_key"})
        if body.profile != "scripted":
            base = nlu.PROFILES[body.profile]
            url = body.base_url or base["base_url"]
            if not nlu.is_local(url):
                return _err(403, "PUBLIC_MODEL_BLOCKED",
                            "Публичная модель: банковские данные не уходят, но текст запросов уйдёт наружу. "
                            "Используйте модель внутри защищённого контура.")
            if body.api_key is not None:
                model_keys[(body.profile, url.rstrip("/"))] = body.api_key.get_secret_value()
        store.set_setting("model_profile", cfg)
        store.log("operator", "model_profile", result=body.profile, data={"model": body.model, "public": body.allow_public})
        return cfg

    @app.get("/api/operator/trace")
    def op_trace(client_id: int | None = None, full: bool = False, x_operator_token: str | None = Header(default=None)):
        if (e := check_operator(x_operator_token)):
            return e
        limit = -1 if full else 500
        return {"agent": store.audit(client_id=client_id, limit=limit), "bank": OperatorBank(http).audit(client_id, limit)}

    return app
