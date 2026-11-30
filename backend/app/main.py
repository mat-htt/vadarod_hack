import asyncio
import hmac
import json
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.exceptions import HTTPException

from .agent import Agent, history, owned_conversation, stopped, tax_mode
from .audit import Audit
from .bank import Bank, digest
from .config import Settings
from .contracts import ActionRequest, BankError, ChatRequest, Identifier, LoginRequest, StopRequest, TransactionsRequest, Write
from .providers import create_provider
from .recurring import RuleAction, RuleRequest, create_rule, prepare_due, rules, update_rule
from .store import Store, json_data, now

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)
SCENARIOS = {
    "balance": "Сколько на расчётном счёте?",
    "ambiguous": "Оплати аренду 1 200 рублей ИП Сидоров",
    "batch": "Оплати ООО Вектор 850 рублей; ООО Орбита 450 рублей, чтобы осталось не меньше 10 000 рублей",
    "shortage": "Оплати ООО Вектор 20 000 рублей",
    "unknown": "Оплати ООО Полярная Звезда 100 рублей",
    "declined": "Оплати ООО Стоп Сервис 150 рублей",
}


class AdminScenario(Write):
    scenario: Literal["balance", "ambiguous", "batch", "shortage", "unknown", "declined"]


class ResetRequest(Write):
    conversation_id: Identifier


class TaxRequest(Write):
    tax_mode: Literal["demo_income", "demo_profit"]


def create_app(settings: Settings | None = None, provider=None):
    cfg = settings or Settings.from_env()
    store = Store(cfg.database, cfg.audit)
    llm = provider or create_provider(cfg)

    def run_due_rules():
        with store.connection(write=True) as conn:
            prepared = prepare_due(conn, llm)
        if prepared:
            store.flush_audit()

    async def rule_worker(stop_signal):
        while not stop_signal.is_set():
            try:
                await asyncio.to_thread(run_due_rules)
            except Exception:
                logger.exception("Could not prepare scheduled drafts")
            try:
                await asyncio.wait_for(stop_signal.wait(), timeout=30)
            except TimeoutError:
                continue

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
        with store.connection(write=True) as conn:
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('session_secret',?)", (secrets.token_hex(32),))
        stop_signal = asyncio.Event()
        worker = asyncio.create_task(rule_worker(stop_signal))
        try:
            yield
        finally:
            stop_signal.set()
            await worker

    app = FastAPI(title="VADAROD Business Bank", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(BankError)
    async def bank_error(_request, error):
        return JSONResponse(error.payload(), status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, error):
        fields = [{"field": ".".join(map(str, item["loc"])), "type": item["type"]} for item in error.errors()]
        return JSONResponse({"code": "INVALID_REQUEST", "message": "Проверьте параметры запроса.",
                             "details": {"fields": fields}}, status_code=422)

    @app.exception_handler(HTTPException)
    async def http_error(_request, error):
        return JSONResponse({"code": "HTTP_ERROR", "message": "Этот запрос недоступен.",
                             "details": {"status": error.status_code}}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(Exception)
    async def internal_error(_request, error):
        logger.error("Unexpected API failure", exc_info=error)
        return JSONResponse({"code": "INTERNAL_ERROR", "message": "Сервис временно недоступен. Повторите запрос.",
                             "details": {}}, status_code=500)

    def session(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)]):
        if credentials is None or len(credentials.credentials) > 128:
            raise BankError("AUTH_REQUIRED", "Выберите роль для входа.", status=401)
        with store.connection() as conn:
            row = conn.execute("SELECT role FROM sessions WHERE token_hash=? AND expires>?",
                               (digest(credentials.credentials), now())).fetchone()
        if row is None:
            raise BankError("AUTH_REQUIRED", "Сеанс истёк. Выберите роль снова.", status=401)
        return row["role"]

    def administrator(role: Annotated[str, Depends(session)]):
        if role != "admin":
            raise BankError("FORBIDDEN", "Доступно только администратору.", status=403)
        return role

    def change(scope, body, function):
        fingerprint = digest(json_data(body.model_dump(mode="json", exclude={"idempotency_key"})))
        status = 200
        with store.connection(write=True) as conn:
            cached = conn.execute("SELECT fingerprint,result FROM idempotency WHERE scope=? AND key=?",
                                  (scope, body.idempotency_key)).fetchone()
            if cached:
                if not secrets.compare_digest(cached["fingerprint"], fingerprint):
                    raise BankError("IDEMPOTENCY_CONFLICT", "Ключ уже использован для другого запроса.", status=409)
                status, result = json.loads(cached["result"])
            else:
                conn.execute("SAVEPOINT command")
                try:
                    result = function(conn)
                except BankError as error:
                    conn.execute("ROLLBACK TO command")
                    status, result = error.status, error.payload()
                conn.execute("RELEASE command")
                if status < 500:
                    conn.execute("INSERT INTO idempotency VALUES (?,?,?,?)", (
                        scope, body.idempotency_key, fingerprint, json_data([status, result]),
                    ))
        try:
            store.flush_audit()
        except (OSError, ValueError):
            logger.exception("Could not export audit; database outbox remains intact")
        return JSONResponse(result, status_code=status)

    @app.get("/health")
    def health():
        with store.connection() as conn:
            conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.post("/session")
    def login(body: LoginRequest):
        def create(conn):
            secret = conn.execute("SELECT value FROM settings WHERE key='session_secret'").fetchone()["value"]
            token = hmac.digest(bytes.fromhex(secret), f"{body.role}:{body.idempotency_key}".encode(), "sha256").hex()
            conn.execute("DELETE FROM sessions WHERE expires<=?", (now(),))
            expiry = (datetime.now(UTC) + timedelta(hours=12)).isoformat(timespec="milliseconds")
            conn.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), body.role, expiry))
            return {"role": body.role, "expires": expiry}

        result = change("login", body, create)
        if result.status_code != 200:
            return result
        with store.connection() as conn:
            secret = conn.execute("SELECT value FROM settings WHERE key='session_secret'").fetchone()["value"]
        token = hmac.digest(bytes.fromhex(secret), f"{body.role}:{body.idempotency_key}".encode(), "sha256").hex()
        return {**json.loads(result.body), "token": token}

    @app.get("/meta")
    def meta(role: Annotated[str, Depends(session)]):
        return {"version": app.version, **llm.metadata(), "role": role}

    @app.get("/overview")
    def overview(role: Annotated[str, Depends(session)]):
        with store.connection() as conn:
            bank = Bank(conn, role, "")
            accounts = bank.get_accounts()
            last_operations = bank.get_recent_transactions(TransactionsRequest(account_id=accounts[0]["id"], limit=4)) if accounts else []
            return {"accounts": accounts, "recent_transactions": last_operations,
                    "stopped": stopped(conn), "tax_mode": tax_mode(conn)}

    @app.put("/settings/tax")
    def update_tax(body: TaxRequest, role: Annotated[str, Depends(session)]):
        def update(conn):
            conn.execute("UPDATE settings SET value=? WHERE key='tax_mode'", (body.tax_mode,))
            Audit(conn, None, body.idempotency_key, role, llm.metadata()["model"]).step(
                "done", "settings_tax", {"mode": body.tax_mode}, {}, "Изменить демонстрационный режим расчёта")
            return {"tax_mode": body.tax_mode}
        return change(f"{role}:tax", body, update)

    @app.get("/conversations")
    def conversations(role: Annotated[str, Depends(session)]):
        with store.connection() as conn:
            return [dict(row) for row in conn.execute(
                """SELECT c.id,c.state,c.updated,
                          (SELECT content FROM messages WHERE conversation_id=c.id AND speaker='user' ORDER BY id LIMIT 1) AS first
                   FROM conversations c WHERE c.role=? ORDER BY c.updated DESC LIMIT 30""", (role,),
            )]

    @app.get("/rules")
    def read_rules(role: Annotated[str, Depends(session)]):
        with store.connection() as conn:
            return rules(conn, role)

    @app.post("/rules")
    def write_rule(body: RuleRequest, role: Annotated[str, Depends(session)]):
        return change(f"{role}:rules", body, lambda conn: create_rule(conn, llm, role, body))

    @app.post("/rules/action")
    def rule_action(body: RuleAction, role: Annotated[str, Depends(session)]):
        return change(f"{role}:rule_action", body, lambda conn: update_rule(conn, llm, role, body))

    @app.get("/conversations/{conversation_id}")
    def conversation(conversation_id: Identifier, role: Annotated[str, Depends(session)]):
        with store.connection() as conn:
            return history(conn, role, conversation_id)

    @app.post("/chat")
    def chat(body: ChatRequest, role: Annotated[str, Depends(session)]):
        return change(f"{role}:chat", body, lambda conn: Agent(
            conn, llm, role, body.idempotency_key, body.conversation_id,
        ).chat(body.message))

    @app.post("/chat/action")
    def action(body: ActionRequest, role: Annotated[str, Depends(session)]):
        return change(f"{role}:action", body, lambda conn: Agent(
            conn, llm, role, body.idempotency_key, body.conversation_id,
        ).action(body.action, body.target))

    @app.get("/admin/audit")
    def audit(role: Annotated[str, Depends(administrator)],
              conversation_id: Identifier | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 80):
        with store.connection() as conn:
            if conversation_id:
                rows = conn.execute("SELECT * FROM audit_events WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                                    (conversation_id, limit))
            else:
                rows = conn.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,))
            return [{"id": row["id"], **json.loads(row["payload"])} for row in rows]

    @app.get("/admin/payments")
    def payments(role: Annotated[str, Depends(administrator)]):
        with store.connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT id,conversation_id,status,total,reserve,reason,created,total_after FROM payments ORDER BY created DESC LIMIT 30",
            )]

    @app.post("/admin/scenarios")
    def scenario(body: AdminScenario, role: Annotated[str, Depends(administrator)]):
        return change("admin:scenario", body, lambda conn: Agent(conn, llm, role, body.idempotency_key).chat(SCENARIOS[body.scenario]))

    @app.post("/admin/reset")
    def reset(body: ResetRequest, role: Annotated[str, Depends(administrator)]):
        def update(conn):
            owned_conversation(conn, role, body.conversation_id)
            conn.execute("UPDATE conversations SET state='done',pending='{}',updated=? WHERE id=?", (now(), body.conversation_id))
            Audit(conn, body.conversation_id, body.idempotency_key, role, llm.metadata()["model"]).step(
                "done", "reset", {}, {}, "Завершить ожидание в диалоге без списания")
            return {"state": "done"}
        return change("admin:reset", body, update)

    @app.put("/admin/stop")
    def stop(body: StopRequest, role: Annotated[str, Depends(administrator)]):
        def update(conn):
            conn.execute("UPDATE settings SET value=? WHERE key='stopped'", (json_data(body.stopped),))
            Audit(conn, None, body.idempotency_key, role, llm.metadata()["model"]).step(
                "done", "stop_ai", {"stopped": body.stopped}, {}, "Изменить режим подтверждения")
            return {"stopped": body.stopped}
        return change("admin:stop", body, update)

    return app


app = create_app()
