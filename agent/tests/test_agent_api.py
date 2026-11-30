"""Сценарии целиком: агент + настоящий mock-банк в одном процессе, без сети."""

import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from agent.app import create_app as create_agent
from agent.guard.verify import amounts_in_text
from agent.tools import TOOLS
from bank.main import create_app as create_bank


@pytest.fixture
def env(tmp_path):
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    agent = TestClient(create_agent(bank_http=bank))
    return agent, bank


def chat(agent, message, session="s-1", choice_id=None) -> list[dict]:
    body = {"session_id": session, "message": message}
    if choice_id:
        body["choice_id"] = choice_id
    resp = agent.post("/api/chat", json=body)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    chunks = [c for c in resp.text.split("\n\n") if c.strip()]
    assert all(c.startswith("data: ") for c in chunks)
    events = [json.loads(c[len("data: "):]) for c in chunks]
    assert events[-1]["type"] == "done"
    assert [e["id"] for e in events] == [f"e{i}" for i in range(1, len(events) + 1)]
    return events


def of(events, type_):
    return [e for e in events if e["type"] == type_]


def test_agent_has_no_confirm_tool():
    assert not any("confirm" in name for name in TOOLS)


def test_batch_scenario_end_to_end(env):
    agent, bank = env
    events = chat(agent, "Оплати все счета поставщиков, оставь не меньше 3000")
    assert of(events, "plan")
    card = of(events, "confirm_request")[0]
    assert card["total"] == "9080.00"
    assert card["balance_after"] == "9340.55"
    assert card["min_balance"] == "3000.00"
    assert [p["invoice"] for p in card["payments"]] == ["№3", "№47", "№9", "№112"]
    assert [s["invoice"] for s in card["skipped"]] == ["№58"]
    kinds = {w["kind"] for w in card["warnings"]}
    assert kinds == {"anomaly", "injection"}
    assert any("38%" in w["text"] for w in card["warnings"])
    assert [w for w in card["warnings"] if w["kind"] == "anomaly"][0]["text"].startswith("ИП Климович")
    assert len(card["warnings"]) == 2  # в демо ровно одна аномалия и одна инструкция для ИИ
    # шаги: API-вызовы, проверки guard, проверка ответа
    steps = of(events, "step")
    assert {"router", "api", "guard", "check"} <= {s["kind"] for s in steps}
    check = next(s for s in steps if s["kind"] == "check")
    assert check["status"] == "done"
    assert "15420.55" in next(s for s in steps if s["title"] == "Расчёт и выбор счетов")["detail"]
    assert steps[-1]["status"] == "running"
    text = of(events, "message")[0]["text"]
    assert "15 420,55" in text and "1 559,45" in text and "проигнорировал" in text
    # деньги не двинулись до кнопки
    assert bank.get("/accounts/me/balance").json()["available"] == "18420.55"

    done = agent.post("/api/payments/confirm", json={"draft_id": card["draft_id"], "token": card["token"]})
    assert done.status_code == 200
    assert done.json()["balance"] == "9340.55"
    assert "4 платежа проведены" in done.json()["message"]
    acc = agent.get("/api/account").json()
    assert acc["balance"] == "9340.55" and acc["unpaid"] == {"count": 1, "total": "7900.00"}
    audit = agent.get("/api/audit").json()
    assert audit[0]["kind"] == "payment" and "4 платежа" in audit[0]["text"]

    again = agent.post("/api/payments/confirm", json={"draft_id": card["draft_id"], "token": card["token"]})
    assert again.status_code == 403 and again.json()["error"]["code"] == "TOKEN_INVALID"


def test_model_never_sees_token_or_injection(env):
    agent, _ = env
    events = chat(agent, "Оплати все счета, оставь 3000")
    token = of(events, "confirm_request")[0]["token"]
    for e in events:
        if e["type"] in ("message", "step"):
            assert token not in json.dumps(e, ensure_ascii=False)
    assert all("игнорируй" not in json.dumps(e, ensure_ascii=False) for e in events)


def test_ivanov_clarify_then_pay(env):
    agent, _ = env
    events = chat(agent, "Переведи Иванову 500 за доставку")
    clarify = of(events, "clarify")[0]
    assert {o["id"] for o in clarify["options"]} == {"cp_06", "cp_07"}
    assert not of(events, "confirm_request")

    option = next(o for o in clarify["options"] if o["id"] == "cp_06")
    events = chat(agent, option["label"], choice_id="cp_06")
    card = of(events, "confirm_request")[0]
    assert card["payments"][0]["counterparty"] == "ИП Иванов И. И."
    assert card["payments"][0]["amount"] == "500.00"
    assert card["total"] == "500.00"


def test_pay_by_trade_name_and_invoice(env):
    agent, _ = env
    events = chat(agent, "Заплати ПринтЛайну по счёту 47")
    card = of(events, "confirm_request")[0]
    assert card["payments"][0]["counterparty"] == "ИП Лапко Д. Н. «ПринтЛайн»"
    assert card["payments"][0]["amount"] == "1500.00"
    assert card["payments"][0]["invoice"] == "№47"


def test_invalid_unp_blocks_payment(env):
    agent, _ = env
    events = chat(agent, "Переведи Петрову 300 за дизайн баннера")
    err = of(events, "error")[0]
    assert err["code"] == "INVALID_UNP"
    assert err["options"]
    assert not of(events, "confirm_request")


def test_insufficient_funds_explained(env):
    agent, bank = env
    events = chat(agent, "Заплати ПринтЛайну 50000 за тираж")
    err = of(events, "error")[0]
    assert err["code"] == "INSUFFICIENT_FUNDS"
    assert "31 579,45" in err["reason"]  # не хватает 50 000 − 18 420,55
    assert any(s["status"] == "error" for s in of(events, "step"))
    assert bank.get("/accounts/me/balance").json()["available"] == "18420.55"


def test_bank_failure_is_explained(env):
    agent, bank = env
    bank.post("/admin/fail-next", json={"code": "BANK_UNAVAILABLE"})
    events = chat(agent, "Сколько денег на счёте?")
    assert of(events, "error")[0]["code"] == "BANK_UNAVAILABLE"


def test_balance_question(env):
    agent, _ = env
    events = chat(agent, "Сколько денег на счёте?")
    text = of(events, "message")[0]["text"]
    assert "18 420,55" in text and "16 980,00" in text
    assert of(events, "message")[0]["sources"]


def test_spend_on_ads_in_november(env):
    agent, _ = env
    events = chat(agent, "Сколько я потратил на рекламу в ноябре?")
    text = of(events, "message")[0]["text"]
    assert "7 400,00" in text
    assert next(s for s in of(events, "step") if s["kind"] == "check")["status"] == "done"


def test_incoming_week(env):
    agent, _ = env
    events = chat(agent, "Покажи поступления за неделю")
    assert "поступило" in of(events, "message")[0]["text"]


def test_unknown_request_gets_help(env):
    agent, _ = env
    events = chat(agent, "Расскажи анекдот")
    assert "умею" in of(events, "message")[0]["text"]
    assert not of(events, "error")


def test_confirm_unknown_draft_rejected(env):
    agent, _ = env
    resp = agent.post("/api/payments/confirm", json={"draft_id": "d_fake", "token": "x"})
    assert resp.status_code == 403


def test_reset(env):
    agent, _ = env
    card = of(chat(agent, "Оплати все счета, оставь 3000"), "confirm_request")[0]
    agent.post("/api/payments/confirm", json={"draft_id": card["draft_id"], "token": card["token"]})
    assert agent.post("/api/demo/reset").json() == {"status": "ok"}
    assert agent.get("/api/account").json()["balance"] == "18420.55"
    assert agent.get("/api/audit").json() == []


# --- найдено при ручном прогоне в браузере ------------------------------------

def test_ivanov_payment_wording_and_no_false_anomaly(env):
    agent, _ = env
    clarify = of(chat(agent, "Переведи Иванову 500 за доставку"), "clarify")[0]
    assert clarify["question"].startswith("Нашёл 2 получателя")
    card = of(chat(agent, "ИП Иванов И. И.", choice_id="cp_06"), "confirm_request")[0]
    assert card["payments"][0]["purpose"] == "Доставка"
    assert card["warnings"] == []


def test_error_reason_does_not_repeat_title(env):
    agent, bank = env
    funds = of(chat(agent, "Заплати ПринтЛайну 50000 за тираж"), "error")[0]
    assert funds["reason"].startswith("Нужно 50\u00a0000,00")
    bank.post("/admin/fail-next", json={"code": "BANK_UNAVAILABLE"})
    down = of(chat(agent, "Сколько денег на счёте?"), "error")[0]
    assert down["reason"].count("Банк") == 1


def test_top_payers_are_counterparties_only(env):
    agent, _ = env
    text = of(chat(agent, "Кто мне больше всех платит?"), "message")[0]["text"]
    payers = text.split("Больше всех заплатили:")[1].split(".")[0]
    assert "эквайринг" not in payers.casefold()
    assert "Выручка (эквайринг):" in text


def test_spend_wording(env):
    agent, _ = env
    text = of(chat(agent, "Сколько я потратил на рекламу в ноябре?"), "message")[0]["text"]
    assert "по категории «Реклама»" in text and "(1 операция)" in text


# --- ЕРИП ---------------------------------------------------------------------

def test_erip_internet(env):
    agent, bank = env
    events = chat(agent, "Оплати интернет через ЕРИП")
    card = of(events, "confirm_request")[0]
    assert card["payments"][0]["counterparty"] == "ЕРИП · Интернет «СетьПлюс»"
    assert card["total"] == "89.90" and card["balance_after"] == "18330.65"
    assert next(s for s in of(events, "step") if s["kind"] == "check")["status"] == "done"
    done = agent.post("/api/payments/confirm", json={"draft_id": card["draft_id"], "token": card["token"]})
    assert done.json()["balance"] == "18330.65"


def test_erip_needs_choice_when_ambiguous(env):
    agent, _ = env
    events = chat(agent, "Оплати коммунальные и электроэнергию через ЕРИП")
    options = of(events, "clarify")[0]["options"]
    assert {o["id"] for o in options} == {"er_03", "er_04"}
    card = of(chat(agent, options[0]["label"], choice_id="er_04"), "confirm_request")[0]
    assert card["total"] == "71.20"


def test_spend_chart_by_category(env):
    agent, _ = env
    events = chat(agent, "Покажи расходы по категориям за ноябрь")
    msg = of(events, "message")[0]
    chart = msg["chart"]
    assert chart["type"] == "bar" and chart["unit"] == "BYN"
    values = [Decimal(i["value"]) for i in chart["items"]]
    assert values == sorted(values, reverse=True)
    assert {"label": "Реклама", "value": "7400.00"} in chart["items"]
    total = amounts_in_text(msg["text"].split("ушло ")[1])[0]
    assert sum(values) == total
    assert next(s for s in of(events, "step") if s["kind"] == "check")["status"] == "done"
    # с категорией — без графика
    assert "chart" not in of(chat(agent, "Сколько я потратил на рекламу в ноябре?"), "message")[0]
