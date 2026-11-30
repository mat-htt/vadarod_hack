"""Каждый готовый сценарий из dev-каталога работает на сценарной заглушке."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from agent.app import create_app as create_agent
from agent.catalog import CATALOG, READY
from bank.main import create_app as create_bank

READY_ITEMS = [i for g in CATALOG for i in g["items"] if i["status"] == READY]


@pytest.mark.parametrize("item", READY_ITEMS, ids=[i["id"] for i in READY_ITEMS])
def test_catalog_scenario(tmp_path, item):
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    agent = TestClient(create_agent(bank_http=bank))
    if item["kind"] == "bank_fail":
        assert agent.post("/api/dev/bank-fail", json={"code": "BANK_UNAVAILABLE"}).status_code == 200
    text = agent.post("/api/chat", json={"session_id": item["id"], "message": item["prompt"]}).text
    events = [json.loads(c[6:]) for c in text.split("\n\n") if c.strip()]
    types = [e["type"] for e in events]
    errors = [e["code"] for e in events if e["type"] == "error"]
    # Всё, что видит пользователь в панели шагов, — по-русски (технические имена только в раскрытом шаге).
    latin = re.compile(r"[A-Za-z_]{3,}")
    for e in events:
        if e["type"] == "step":
            assert not latin.search(e["title"]), e["title"]
        if e["type"] == "message":
            assert not any(latin.search(src["label"]) for src in e["sources"]), e["sources"]
    if item["expect_error"]:
        assert errors == [item["expect_error"]]
    else:
        assert errors == []
        assert item["expect_event"] in types


def test_catalog_endpoint(tmp_path):
    bank = TestClient(create_bank(db_path=tmp_path / "bank.db"))
    agent = TestClient(create_agent(bank_http=bank))
    data = agent.get("/api/dev/scenarios").json()
    assert data["provider"] == "scripted"
    assert {g["id"] for g in data["groups"]} >= {"payments", "errors", "analytics", "planned"}
