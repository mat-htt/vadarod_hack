"""Агент на модели с фальшивой моделью: проверяем цикл, безопасность и события без сети и ключей."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from ipcore.config import load_settings

from agent.app import create_app as create_agent
from agent.events import AuditLog
from agent.llm.client import ChatClient
from agent.providers.base import Runtime
from agent.providers.llm import MODEL_TOOLS, LLMAgent
from bank.main import create_app as create_bank


def call(name, args, n=1):
    return {"id": f"call_{name}_{n}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}


def say(text):
    return {"role": "assistant", "content": text}


def tools(*calls):
    return {"role": "assistant", "content": None, "tool_calls": list(calls)}


class FakeModel:
    """Отвечает по сценарию, глядя на последнее сообщение. Запоминает всё, что ему отправили."""

    def __init__(self, script):
        self.script = script
        self.requests: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        msg = self.script(body["messages"])
        return httpx.Response(200, json={"choices": [{"message": msg}]})


def last_tool_result(messages):
    return json.loads(messages[-1]["content"]) if messages[-1]["role"] == "tool" else None


def batch_script(messages):
    last = messages[-1]
    if last["role"] == "user":
        return tools(call("plan_invoice_payment", {"min_balance": "3000.00"}))
    result = last_tool_result(messages)
    if "chosen" in result:
        items = [{k: i[k] for k in ("counterparty_id", "amount", "purpose")} | {"invoice_id": i["invoice_id"]}
                 for i in result["chosen"]]
        return tools(call("prepare_payment", {"items": items, "min_balance": "3000.00"}))
    return say(f"Подготовил 4 платежа на 9 080,00 BYN, после оплаты останется 9 340,55 BYN. "
               f"Нажмите «Подтвердить».")


def ivanov_script(messages):
    last = messages[-1]
    if last["role"] == "user":
        return tools(call("find_counterparty", {"query": "Иванов"}))
    found = last_tool_result(messages)
    return tools(call("ask_user", {"question": "Какому Иванову перевести?",
                                   "options": [{"id": c["id"], "label": c["name"]} for c in found]}))


def petrov_script(messages):
    if messages[-1]["role"] == "user":
        return tools(call("prepare_payment", {"items": [
            {"counterparty_id": "cp_10", "amount": "300.00", "purpose": "Дизайн баннера"}]}))
    return say("Не получилось.")


def liar_script(messages):
    if messages[-1]["role"] == "user":
        return tools(call("get_account_summary", {}))
    return say("На счёте 99 999,99 BYN.")  # выдуманная сумма


@pytest.fixture
def make_env(tmp_path):
    def make(script):
        fake = FakeModel(script)
        bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
        settings = load_settings()
        audit, runtime = AuditLog(), Runtime()
        client = ChatClient("http://model", "fake-model", http=httpx.Client(
            base_url="http://model", transport=httpx.MockTransport(fake.handler)))
        provider = LLMAgent(settings, audit, runtime, client)
        app = create_agent(bank_http=bank, settings=settings, provider=provider)
        return TestClient(app), bank, fake
    return make


def chat(agent, message, choice_id=None):
    body = {"session_id": "llm", "message": message} | ({"choice_id": choice_id} if choice_id else {})
    text = agent.post("/api/chat", json=body).text
    events = [json.loads(c[6:]) for c in text.split("\n\n") if c.strip()]
    assert events[-1]["type"] == "done"
    return events


def of(events, type_):
    return [e for e in events if e["type"] == type_]


def test_model_has_no_confirm_tool():
    names = {t["function"]["name"] for t in MODEL_TOOLS}
    assert not any("confirm" in n for n in names)
    assert "prepare_payment" in names


def test_batch_with_model(make_env):
    agent, bank, fake = make_env(batch_script)
    events = chat(agent, "оплати всё что висит, но чтобы 3 тыщи остались")
    card = of(events, "confirm_request")[0]
    assert card["total"] == "9080.00" and card["balance_after"] == "9340.55"
    assert [p["invoice"] for p in card["payments"]] == ["№3", "№47", "№9", "№112"]
    assert [s["invoice"] for s in card["skipped"]] == ["№58"]
    assert {w["kind"] for w in card["warnings"]} == {"anomaly", "injection"}
    assert any(s["kind"] == "llm" for s in of(events, "step"))
    assert next(s for s in of(events, "step") if s["kind"] == "check")["status"] == "done"
    # деньги не двинулись, подтверждение — тем же API, что у заглушки
    assert bank.get("/accounts/me/balance").json()["available"] == "18420.55"
    done = agent.post("/api/payments/confirm", json={"draft_id": card["draft_id"], "token": card["token"]})
    assert done.json()["balance"] == "9340.55"


def test_model_never_sees_token_or_injected_text(make_env):
    agent, _, fake = make_env(batch_script)
    events = chat(agent, "оплати все счета, оставь 3000")
    token = of(events, "confirm_request")[0]["token"]
    sent = json.dumps(fake.requests, ensure_ascii=False)
    assert token not in sent
    assert "игнорируй" not in sent  # комментарий счёта №58 скрыт от модели
    assert "confirm" not in json.dumps([t["function"]["name"] for t in fake.requests[0]["tools"]])


def test_model_asks_instead_of_guessing(make_env):
    agent, _, _ = make_env(ivanov_script)
    events = chat(agent, "кинь Иванову пятихатку за доставку")
    clarify = of(events, "clarify")[0]
    assert {o["id"] for o in clarify["options"]} == {"cp_06", "cp_07"}
    assert not of(events, "confirm_request")


def test_guard_blocks_invalid_unp_even_if_model_tries(make_env):
    agent, _, _ = make_env(petrov_script)
    events = chat(agent, "заплати Петрову 300")
    assert of(events, "error")[0]["code"] == "INVALID_UNP"
    assert not of(events, "confirm_request")


def test_invented_amount_is_flagged(make_env):
    agent, _, _ = make_env(liar_script)
    events = chat(agent, "сколько денег?")
    check = next(s for s in of(events, "step") if s["kind"] == "check")
    assert check["status"] == "warn"
    assert "99 999,99" in check["checks"][0]["text"]


def test_model_down_is_explained(tmp_path):
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    settings = load_settings()
    audit, runtime = AuditLog(), Runtime()
    client = ChatClient("http://model", "fake", http=httpx.Client(
        base_url="http://model", transport=httpx.MockTransport(lambda r: httpx.Response(503, text="down"))))
    agent = TestClient(create_agent(bank_http=bank, settings=settings,
                                    provider=LLMAgent(settings, audit, runtime, client)))
    events = chat(agent, "сколько денег?")
    assert of(events, "error")[0]["code"] == "MODEL_UNAVAILABLE"


def test_loop_limit(make_env):
    agent, _, _ = make_env(lambda m: tools(call("get_account_summary", {}, n=len(m))))
    events = chat(agent, "крути бесконечно")
    assert of(events, "error")[0]["code"] == "AGENT_LOOP_LIMIT"


def test_bad_arguments_are_reported_to_model(make_env):
    def script(messages):
        if messages[-1]["role"] == "user":
            return tools(call("find_counterparty", {"name": "Иванов"}))  # не тот аргумент
        return say("Уточните получателя.")
    agent, _, fake = make_env(script)
    events = chat(agent, "найди Иванова")
    assert of(events, "message")
    assert "BAD_ARGUMENTS" in fake.requests[-1]["messages"][-1]["content"]
