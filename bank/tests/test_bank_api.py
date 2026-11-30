from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from ipcore.config import load_settings

from bank.main import create_app

D = Decimal
BATCH = ["inv_3", "inv_47", "inv_9", "inv_112"]


@pytest.fixture
def make_client(tmp_path):
    def make(**overrides):
        settings = replace(load_settings(), **overrides)
        app = create_app(db_path=tmp_path / "bank.db", settings=settings)
        return TestClient(app)
    return make


@pytest.fixture
def client(make_client):
    return make_client()


def invoice_items(client, ids):
    invoices = {i["id"]: i for i in client.get("/invoices", params={"status": "unpaid"}).json()}
    return [
        {"counterparty_id": invoices[i]["counterparty_id"], "amount": invoices[i]["amount"],
         "purpose": invoices[i]["purpose"], "invoice_id": i}
        for i in ids
    ]


def prepare(client, items, key="k-1"):
    return client.post("/payments/prepare", json={"items": items, "idempotency_key": key})


def error_code(resp):
    return resp.json()["error"]["code"]


# --- чтение -------------------------------------------------------------------

def test_account(client):
    me = client.get("/accounts/me").json()
    assert me["name"] == "ИП Ковальчук А. С."
    assert me["unp"] == "191234563"
    assert me["balance"] == "18420.55"
    assert me["tax_regime"] == "usn"
    assert me["daily_limit"] == "20000.00" and me["spent_today"] == "0.00"
    assert client.get("/accounts/me/balance").json() == {"available": "18420.55", "currency": "BYN"}


def test_change_tax_regime(client):
    assert client.patch("/accounts/me", json={"tax_regime": "single"}).json()["tax_regime"] == "single"
    resp = client.patch("/accounts/me", json={"tax_regime": "ooo"})
    assert resp.status_code == 422


def test_transactions_filters(client):
    ads = client.get("/transactions", params={
        "category": "Реклама", "date_from": "2026-11-01", "date_to": "2026-11-30"}).json()
    assert sum(D(t["amount"]) for t in ads) == D("7400.00")
    incoming = client.get("/transactions", params={"direction": "in"}).json()
    assert incoming and all(t["direction"] == "in" for t in incoming)
    logistik = client.get("/transactions", params={"counterparty_id": "cp_04"}).json()
    assert len(logistik) == 6
    assert logistik[0]["counterparty"] == "ИП Климович П. С. «ЛогистикПро»"


def test_counterparty_search(client):
    ivanovs = client.get("/counterparties", params={"q": "иванов"}).json()
    assert {c["id"] for c in ivanovs} == {"cp_06", "cp_07"}
    by_trade = client.get("/counterparties", params={"q": "ПРИНТЛАЙН"}).json()
    assert [c["id"] for c in by_trade] == ["cp_02"]
    unp = by_trade[0]["unp"]
    assert [c["id"] for c in client.get("/counterparties", params={"q": unp}).json()] == ["cp_02"]
    assert len(client.get("/counterparties").json()) == 10
    assert client.get("/counterparties/cp_02").json()["display"] == "ИП Лапко Д. Н. «ПринтЛайн»"
    assert error_code(client.get("/counterparties/cp_99")) == "NOT_FOUND"


def test_unpaid_invoices(client):
    invoices = client.get("/invoices", params={"status": "unpaid"}).json()
    assert [i["number"] for i in invoices] == ["№3", "№47", "№9", "№112", "№58"]
    assert sum(D(i["amount"]) for i in invoices) == D("16980.00")
    assert invoices[0]["counterparty"] == "ИП Савчук О. В."


# --- двухфазный платёж --------------------------------------------------------

def test_batch_payment_end_to_end(client):
    draft = prepare(client, invoice_items(client, BATCH)).json()
    assert draft["total"] == "9080.00"
    assert draft["balance_after"] == "9340.55"
    assert draft["token"] and draft["draft_id"]
    # черновик деньги не двигает
    assert client.get("/accounts/me/balance").json()["available"] == "18420.55"

    done = client.post("/payments/confirm", json={"draft_id": draft["draft_id"], "token": draft["token"]}).json()
    assert done["status"] == "done"
    assert len(done["payment_ids"]) == 4
    assert done["balance"] == "9340.55"
    assert client.get("/accounts/me/balance").json()["available"] == "9340.55"
    assert client.get("/accounts/me").json()["spent_today"] == "9080.00"
    unpaid = client.get("/invoices", params={"status": "unpaid"}).json()
    assert [i["number"] for i in unpaid] == ["№58"]
    out_today = client.get("/transactions", params={"date_from": "2026-11-30", "direction": "out"}).json()
    assert sum(D(t["amount"]) for t in out_today) == D("9080.00")


def test_token_is_single_use(client):
    draft = prepare(client, invoice_items(client, ["inv_9"])).json()
    body = {"draft_id": draft["draft_id"], "token": draft["token"]}
    assert client.post("/payments/confirm", json=body).status_code == 200
    again = client.post("/payments/confirm", json=body)
    assert again.status_code == 403 and error_code(again) == "TOKEN_INVALID"
    assert client.get("/accounts/me/balance").json()["available"] == "18100.55"


def test_wrong_token_changes_nothing(client):
    draft = prepare(client, invoice_items(client, ["inv_9"])).json()
    resp = client.post("/payments/confirm", json={"draft_id": draft["draft_id"], "token": "guess"})
    assert error_code(resp) == "TOKEN_INVALID"
    assert client.get("/accounts/me/balance").json()["available"] == "18420.55"


def test_expired_token(make_client):
    client = make_client(token_ttl_seconds=-1)
    draft = prepare(client, invoice_items(client, ["inv_9"])).json()
    resp = client.post("/payments/confirm", json={"draft_id": draft["draft_id"], "token": draft["token"]})
    assert resp.status_code == 403 and error_code(resp) == "TOKEN_EXPIRED"


def test_idempotent_prepare(client):
    items = invoice_items(client, ["inv_3"])
    first = prepare(client, items, key="same").json()
    second = prepare(client, items, key="same").json()
    assert first["draft_id"] == second["draft_id"]
    other = prepare(client, invoice_items(client, ["inv_9"]), key="same")
    assert other.status_code == 409 and error_code(other) == "DUPLICATE_PAYMENT"


def test_invoice_cannot_be_paid_twice(client):
    items = invoice_items(client, ["inv_47"])
    d1 = prepare(client, items, key="a").json()
    client.post("/payments/confirm", json={"draft_id": d1["draft_id"], "token": d1["token"]})
    again = prepare(client, items, key="b")
    assert error_code(again) == "DUPLICATE_PAYMENT"


def test_invalid_unp_rejected(client):
    resp = prepare(client, [{"counterparty_id": "cp_10", "amount": "300.00", "purpose": "Дизайн баннера"}])
    assert resp.status_code == 422 and error_code(resp) == "INVALID_UNP"


def test_insufficient_funds(client):
    resp = prepare(client, [{"counterparty_id": "cp_02", "amount": "20000.00", "purpose": "Тираж"}])
    assert resp.status_code == 409 and error_code(resp) == "INSUFFICIENT_FUNDS"


def test_bad_amounts(client):
    for amount in ["0", "-5.00", "1.234", "сто"]:
        resp = prepare(client, [{"counterparty_id": "cp_02", "amount": amount, "purpose": "x"}])
        assert resp.status_code == 422 and error_code(resp) == "INVALID_AMOUNT", amount


def test_daily_limit(make_client):
    client = make_client(daily_limit=D("1000.00"))
    resp = prepare(client, [{"counterparty_id": "cp_02", "amount": "1500.00", "purpose": "Тираж"}])
    assert error_code(resp) == "DAILY_LIMIT_EXCEEDED"


def test_unknown_counterparty(client):
    resp = prepare(client, [{"counterparty_id": "cp_99", "amount": "10.00", "purpose": "x"}])
    assert resp.status_code == 404 and error_code(resp) == "NOT_FOUND"


def test_invoice_amount_must_match(client):
    items = invoice_items(client, ["inv_3"])
    items[0]["amount"] = "100.00"
    assert error_code(prepare(client, items)) == "INVALID_AMOUNT"


# --- демо-управление ----------------------------------------------------------

def test_fail_next_then_recover(client):
    client.post("/admin/fail-next", json={"code": "BANK_UNAVAILABLE"})
    resp = client.get("/accounts/me/balance")
    assert resp.status_code == 503 and error_code(resp) == "BANK_UNAVAILABLE"
    assert client.get("/accounts/me/balance").status_code == 200


def test_reset_restores_demo(client):
    draft = prepare(client, invoice_items(client, BATCH)).json()
    client.post("/payments/confirm", json={"draft_id": draft["draft_id"], "token": draft["token"]})
    assert client.post("/admin/reset").json() == {"status": "ok"}
    assert client.get("/accounts/me/balance").json()["available"] == "18420.55"
    assert len(client.get("/invoices", params={"status": "unpaid"}).json()) == 5


# --- ЕРИП ---------------------------------------------------------------------

def test_erip_search_and_pay(client):
    found = client.get("/erip/services", params={"q": "интернет"}).json()
    assert [s["id"] for s in found] == ["er_01"]
    assert found[0]["to_pay"] == "89.90"
    assert len(client.get("/erip/services").json()) == 4
    assert [s["id"] for s in client.get("/erip/services", params={"q": "коммуналку"}).json()] == ["er_03"]

    draft = prepare(client, [{"erip_service_id": "er_01", "amount": "89.90", "purpose": "Интернет, декабрь"}]).json()
    assert draft["items"][0]["counterparty"] == "ЕРИП · Интернет «СетьПлюс»"
    assert draft["balance_after"] == "18330.65"
    client.post("/payments/confirm", json={"draft_id": draft["draft_id"], "token": draft["token"]})
    assert client.get("/accounts/me/balance").json()["available"] == "18330.65"
    assert client.get("/erip/services/er_01").json()["to_pay"] == "0.00"
    last = client.get("/transactions", params={"date_from": "2026-11-30"}).json()[-1]
    assert last["category"] == "Связь и интернет" and last["purpose"].startswith("ЕРИП: Интернет")


def test_erip_unknown_service(client):
    resp = prepare(client, [{"erip_service_id": "er_99", "amount": "10.00", "purpose": "x"}])
    assert error_code(resp) == "NOT_FOUND"
