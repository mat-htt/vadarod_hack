"""SOL-6.2: агент-композитор + банк /api/v1 в одном процессе, без сети и без модели.

Покрывает M01–M07, безопасность подтверждения (кнопка, хеш, двойной клик, «нет», молчание),
ошибки (500/502/504, пустой результат, неоднозначность, невалидный ввод), «где мои деньги», три языка.
"""

import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from agent.nlu import LLMIntentParser, ModelBlocked, is_local, to_intent
from agent.server import create_app as create_agent
from agent.store import AgentStore, mask
from bank.dataset import build
from bank.main import create_app as create_bank

OP = {"X-Operator-Token": "op-test"}
C20, C22 = 2000000020, 2000000022


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_TOKEN", "op-test")
    monkeypatch.setenv("ABS_DELAY_SECONDS", "0")
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    store = AgentStore(tmp_path / "agent.db")
    agent = TestClient(create_agent(bank_http=bank, store=store))
    assert agent.get("/api/session").status_code == 200
    return agent, bank, store


def chat(agent, message="", conv=None, choice=None, locale=None):
    r = agent.post("/api/chat", json={"conversation_id": conv, "message": message, "choice_id": choice, "locale": locale})
    assert r.status_code == 200, r.text
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "run" and events[-1]["type"] == "done"
    assert all(e["v"] == 2 and e["run_id"] == events[0]["run_id"] for e in events)
    return events[0]["conversation_id"], events


def of(events, type_):
    return [e for e in events if e["type"] == type_]


def confirm(agent, conv, card, **over):
    body = {"conversation_id": conv, "document_id": card["document_id"], "version": card["version"],
            "document_hash": card["document_hash"], **over}
    sms = agent.post("/api/payments/demo-sms", json=body)
    if sms.is_success:
        body["sms_code"] = sms.json()["code"]
    return agent.post("/api/payments/confirm", json=body)


def prepare(agent, text="заплати Гамме 500 за материалы"):
    conv, ev = chat(agent, text)
    cards = of(ev, "confirm_request")
    assert cards, [e for e in ev if e["type"] in ("error", "clarify", "message")]
    return conv, cards[0], ev


# --- M01 / M02: найти последний платёж с уточнением и источником --------------------------------
def test_find_last_supplier_payment_clarifies_then_cites_source(env):
    agent, _, _ = env
    conv, ev = chat(agent, "Найди мой последний платёж поставщику")
    q = of(ev, "clarify")[0]
    assert {o["id"] for o in q["options"]} == {"cp:CP-001", "cp:CP-002", "cp:CP-003"}
    conv, ev = chat(agent, conv=conv, choice="cp:CP-001")
    card = of(ev, "doc_card")[0]["document"]
    assert card["amount"] == "840.50"
    assert "/documents" in of(ev, "message")[-1]["text"]
    conv, ev = chat(agent, "почему?", conv)
    exp = of(ev, "explanation")[0]
    assert exp["facts"] and all(f.get("ref") for f in exp["facts"])


# --- M03 + безопасность: повтор → карточка → кнопка → принят ≠ исполнен ---------------------------
def test_repeat_confirm_by_button_only(env):
    agent, _, store = env
    conv, _ = chat(agent, "Найди последний платёж Альфе")
    conv, ev = chat(agent, "повтори его", conv)
    card = of(ev, "confirm_request")[0]
    assert card["amount"] == "840.50" and card["payee"]["name"] == "ООО Альфа"
    assert "code" not in json.dumps(card).lower().replace("doc_code", "")  # код подтверждения не уходит в браузер
    assert any("Подтвердите отправку" in m["text"] for m in of(ev, "message"))
    # «да» в чате денег не двигает
    _, ev = chat(agent, "да", conv)
    assert store.confirmation(card["document_id"], card["version"])["state"] == "awaiting"
    r = confirm(agent, conv, card)
    assert r.status_code == 200 and r.json()["document"]["status_id"] in (17020, 17041)
    again = confirm(agent, conv, card)
    assert again.status_code == 409
    log = store.audit(kinds=("confirmation",))
    assert {e["action"] for e in log} >= {"user_confirmed", "bank_accepted"}


def test_stale_hash_and_foreign_session_rejected(env):
    agent, bank, _ = env
    conv, card, _ = prepare(agent)
    assert confirm(agent, conv, card, document_hash="0" * 64).status_code == 409
    other = TestClient(agent.app)
    other.get("/api/session")
    assert other.post("/api/payments/confirm", json={"conversation_id": conv, "document_id": card["document_id"],
                                                     "version": card["version"], "document_hash": card["document_hash"]}).status_code == 404


def test_no_cancels_and_revokes(env):
    agent, _, store = env
    conv, card, _ = prepare(agent)
    _, ev = chat(agent, "нет", conv)
    assert store.confirmation(card["document_id"], card["version"])["state"] == "cancelled"
    assert confirm(agent, conv, card).status_code == 409
    doc = agent.get(f"/api/documents/{card['document_id']}").json()
    assert doc["status"]["id"] == 17070


def test_silence_expires_draft(env):
    agent, _, store = env
    conv, card, _ = prepare(agent)
    past = (datetime.now().astimezone() - timedelta(seconds=1)).isoformat()
    store._x("UPDATE confirmations SET expires = ? WHERE doc_id = ?", (past, card["document_id"]))
    agent.get(f"/api/conversations/{conv}")
    assert store.confirmation(card["document_id"], card["version"])["state"] == "expired"
    assert confirm(agent, conv, card).status_code == 409


def test_cancel_button(env):
    agent, _, _ = env
    conv, card, _ = prepare(agent)
    r = agent.post("/api/payments/cancel", json={"conversation_id": conv, "document_id": card["document_id"],
                                                 "version": card["version"]})
    assert r.status_code == 200


# --- ошибки ------------------------------------------------------------------------------------
def test_invalid_iban_of_beta_blocks_draft(env):
    agent, _, _ = env
    conv, ev = chat(agent, "переведи Бете 100 рублей")
    opt = of(ev, "clarify")[0]["options"][0]["id"]
    _, ev = chat(agent, conv=conv, choice=opt)
    assert of(ev, "error")[0]["code"] == "INVALID_IBAN"
    assert not of(ev, "confirm_request")


@pytest.mark.parametrize("text", ["переведи Альфе -50", "переведи Альфе 0 BYN"])
def test_invalid_amount(env, text):
    agent, _, _ = env
    _, ev = chat(agent, text)
    assert of(ev, "error")[0]["code"] == "INVALID_AMOUNT"
    assert not of(ev, "confirm_request")


def test_limit_exceeded(env):
    agent, _, _ = env
    _, ev = chat(agent, "заплати Гамме 500000 за материалы")
    assert of(ev, "error")[0]["code"] == "LIMIT_EXCEEDED"


def test_insufficient_funds_client_22(env):
    agent, _, _ = env
    agent.post("/api/session", json={"client_id": C22})
    _, ev = chat(agent, "оплати Дзете 50 за услуги")
    assert of(ev, "error")[0]["code"] == "INSUFFICIENT_FUNDS"


@pytest.mark.parametrize("status", [500, 502, 504])
def test_bank_failure_nothing_changed(env, status):
    agent, _, _ = env
    assert agent.post("/api/operator/fail-next", json={"status": status}, headers=OP).status_code == 200
    _, ev = chat(agent, "какой баланс?")
    err = of(ev, "error")[0]
    assert err["code"] == "BANK_UNAVAILABLE" and err["http_status"] == status
    assert any(c["id"] == "action:retry" for c in err["choices"])


def test_empty_and_unknown(env):
    agent, _, _ = env
    assert agent.post("/api/chat", json={"message": "  "}).status_code == 422
    _, ev = chat(agent, "ывапролд")
    assert of(ev, "message")[0].get("suggestions")


# --- M04/M05: прогноз и кассовый разрыв -------------------------------------------------------------
def test_forecast_shortfall_client_22(env):
    agent, bank, _ = env
    bank.app.state.v1.reset(build())  # Test fixture with a scheduled debit
    agent.post("/api/session", json={"client_id": C22})
    _, ev = chat(agent, "Хватит ли денег до конца месяца?")
    fc = of(ev, "forecast_card")[0]
    assert fc["shortfall"] == "102.00"


# --- «где мои деньги» на трёх языках ------------------------------------------------------------------
@pytest.mark.parametrize("text,locale", [("где мои деньги?? не пришло!!", "ru"), ("Дзе мае грошы?", "be"),
                                          ("Where is my money?", "en")])
def test_where_money_panic(env, text, locale):
    agent, bank, _ = env
    bank.app.state.v1.reset(build())  # Test fixture with a pending transfer
    _, ev = chat(agent, text, locale=locale)
    items = of(ev, "status_card")[0]["items"]
    assert any(i["status_id"] == 17020 for i in items)


# --- оператор, сессия, журнал -------------------------------------------------------------------------
def test_operator_requires_token_and_blocks_public_model(env):
    agent, _, _ = env
    assert agent.post("/api/operator/reset").status_code == 401
    r = agent.post("/api/operator/model", headers=OP, json={"profile": "openai_compatible",
                                                            "base_url": "https://api.example.com/v1", "model": "x"})
    assert r.json()["error"]["code"] == "PUBLIC_MODEL_BLOCKED"
    assert agent.post("/api/operator/ai-stop?stopped=true", headers=OP).status_code == 200
    _, ev = chat(agent, "какой баланс?")
    assert of(ev, "error")[0]["code"] == "AI_STOPPED"


def test_session_cookie_is_httponly_strict(tmp_path, monkeypatch):
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    agent = TestClient(create_agent(bank_http=bank, store=AgentStore(tmp_path / "a.db")))
    cookie = agent.get("/api/session").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_audit_masks_iban(env):
    agent, _, _ = env
    prepare(agent)
    text = agent.get("/api/audit/export").text
    assert "BY23BPSB30121962750139330010" not in text
    assert mask("BY23BPSB30121962750139330010") == "BY••••0010"


# --- профиль модели: публичный запрещён без разрешения, ответ модели перепроверяется ----------------------
def test_nlu_policy_and_parsing():
    assert is_local("http://ollama:11434") and is_local("http://localhost:1234/v1")
    assert not is_local("https://api.openai.com/v1")
    with pytest.raises(ModelBlocked):
        LLMIntentParser("openai_compatible", "https://api.openai.com/v1", "gpt")
    i = to_intent('{"intent":"new_payment","confidence":0.9,"slots":{"recipient":"Alfa","amount":"100"}}', "pay Alfa 100")
    assert i.name == "new_payment" and i.slots["amount"]["value"] == "100"
    with pytest.raises(ValueError):
        to_intent('{"intent":"transfer_all_money"}', "x")

def test_demo_sms_required_and_why_after_sign(env):
    agent, _, _ = env
    conv, card, _ = prepare(agent)
    body = {k: card[k] for k in ("document_id", "version", "document_hash")}
    body["conversation_id"] = conv
    assert agent.post("/api/payments/confirm", json=body).status_code == 422
    assert confirm(agent, conv, card).is_success
    _, events = chat(agent, "почему?", conv)
    exp = of(events, "explanation")[0]
    assert exp["intent"] == "confirmation" and exp["facts"]


def test_organizer_data_and_failure_survives_refresh(env):
    agent, bank, _ = env
    assert not bank.app.state.v1._q("SELECT id FROM v1_documents WHERE origin='team'")
    agent.post("/api/operator/fail-next", headers=OP, json={"status":500})
    assert agent.get("/api/overview").is_success
    _, events = chat(agent, "баланс")
    assert of(events, "error")[0]["code"] == "BANK_UNAVAILABLE"

def test_followup_period_and_empty_explanation(env):
    agent, _, _ = env
    conv, events = chat(agent, "Найди последний платёж Альфе")
    assert of(events, "doc_card")
    _, events = chat(agent, "А за январь 2020?", conv)
    assert not of(events, "doc_card")
    assert any(o["id"] == "period:all" for o in of(events, "clarify")[-1]["options"])
    _, why = chat(agent, "Почему?", conv)
    assert of(why, "explanation")[0]["gaps"]


def test_rule_dependency_requires_signed_parent(env, monkeypatch):
    from bank.v1 import now
    agent, bank, _ = env
    body = {"counterpartyId":"CP-001", "amount":"5.00", "purpose":"Проверка цепочки", "interval":"monthly",
            "startDate":now().date().isoformat()}
    parent = agent.post("/api/rules", json=body).json()
    child = agent.post("/api/rules", json={**body, "dependsOn":parent["id"]}).json()
    for rule in (child,parent):
        assert agent.post("/api/rules/"+rule["id"], json={"action":"activate"}).is_success
    database = bank.app.state.v1
    def drafts(rule):
        return database._q("SELECT doc_id FROM v1_rule_runs WHERE rule_id=?", (rule["id"],))
    assert drafts(parent) and not drafts(child)
    doc = drafts(parent)[0]["doc_id"]
    card = agent.post(f"/api/documents/{doc}/prepare-confirm").json()
    assert confirm(agent,card["conversation_id"],card).is_success
    after_execution = now() + timedelta(seconds=database.abs_delay + 1)
    monkeypatch.setattr("bank.v1.now", lambda: after_execution)
    database.tick()
    assert len(drafts(child)) == 1
    database.tick()
    assert len(drafts(child)) == 1


def test_model_key_never_echoed_and_scoped(env):
    agent, _, store = env
    body = {"profile":"openai_compatible","model":"test","base_url":"http://llm:8080/v1","api_key":"qa-only-value"}
    response = agent.post("/api/operator/model",headers=OP,json=body)
    assert response.is_success and "qa-only-value" not in response.text
    assert "api_key" not in store.setting("model_profile")
    assert all("qa-only-value" not in str(row) for row in store.audit(limit=50))

def test_repeat_after_confirmation_and_save_frequent_template(env):
    agent, _, _ = env
    conv, first, _ = prepare(agent)
    assert agent.post("/api/templates", json={"document_id": first["document_id"]}).status_code == 409
    assert confirm(agent, conv, first).is_success

    _, events = chat(agent, "оплати ещё раз", conv)
    second = of(events, "confirm_request")[0]
    assert second["source_document"]["id"] == first["document_id"]
    assert second["document_id"] != first["document_id"]
    assert confirm(agent, conv, second).is_success
    history = agent.get(f"/api/conversations/{conv}").json()["events"]
    offers = of(history, "template_offer")
    assert [offer["frequent"] for offer in offers] == [False, True]

    saved = agent.post("/api/templates", json={"document_id": second["document_id"], "name": "Материалы"})
    assert saved.status_code == 201
    template = saved.json()
    assert template["name"] == "Материалы"
    assert agent.post("/api/templates", json={"document_id": first["document_id"]}).json()["id"] == template["id"]
    _, events = chat(agent, choice="action:template=" + template["id"])
    assert of(events, "confirm_request")[0]["amount"] == second["amount"]

    _, events = chat(agent, "Повтори платёж Неизвестному поставщику", conv)
    assert of(events, "clarify") and not of(events, "confirm_request")
    agent.post("/api/session", json={"client_id": C22})
    assert agent.get("/api/templates").json() == []
    _, events = chat(agent, choice="action:template=" + template["id"])
    assert not of(events, "confirm_request")
    agent.post("/api/session", json={"client_id": C20})
    assert agent.delete("/api/templates/" + template["id"]).is_success
    assert agent.get("/api/templates").json() == []
