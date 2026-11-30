"""Взносы ИП в ФСЗН: правило «35 % дохода, не больше 35 % от 12 МЗП»."""

import json
from decimal import Decimal

from fastapi.testclient import TestClient

from agent.app import create_app as create_agent
from agent.calc.fszn import calc_fszn
from bank.main import create_app as create_bank

D = Decimal


def test_income_above_cap():
    c = calc_fszn(D("90000.00"), D("858.00"), D("0.35"))
    assert c.capped and c.cap_base == D("10296.00")
    assert c.contribution == D("3603.60")
    assert "35% × 10296.00 = 3603.60" in c.formula[-1]


def test_income_below_cap():
    c = calc_fszn(D("6000.00"), D("858.00"), D("0.35"))
    assert not c.capped and c.contribution == D("2100.00")


def test_partial_year_cap_by_months():
    c = calc_fszn(D("50000.00"), D("858.00"), D("0.35"), months=4)
    assert c.cap_base == D("3432.00") and c.contribution == D("1201.20")


def test_fszn_scenario(tmp_path):
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    agent = TestClient(create_agent(bank_http=bank))
    text = agent.post("/api/chat", json={"session_id": "f", "message": "Сколько платить в ФСЗН и когда?"}).text
    events = [json.loads(c[6:]) for c in text.split("\n\n") if c.strip()]
    card = next(e for e in events if e["type"] == "confirm_request")
    assert card["total"] == "3603.60"
    assert card["payments"][0]["counterparty"] == "ЕРИП · ФСЗН: взносы ИП за себя"
    msg = next(e for e in events if e["type"] == "message")["text"]
    assert "31.03.2027" in msg and "3\u00a0603,60" in msg
    assert next(e for e in events if e["type"] == "step" and e["kind"] == "check")["status"] == "done"
    done = agent.post("/api/payments/confirm", json={"draft_id": card["draft_id"], "token": card["token"]}).json()
    assert done["status"] == "done"
    # после уплаты повторный запрос говорит, что всё уплачено
    again = agent.post("/api/chat", json={"session_id": "f", "message": "Сколько платить в ФСЗН?"}).text
    assert "уже уплачены" in again
