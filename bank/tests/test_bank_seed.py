from collections import Counter
from decimal import Decimal

from ipcore.iban import validate_iban
from ipcore.unp import validate_unp

from bank.seed import ADS, INJECTION_COMMENT, PERIOD_END, PERIOD_START, generate

D = Decimal


def test_is_deterministic():
    assert generate(42) == generate(42)


def test_profile_matches_mockup():
    data = generate()
    assert data.profile.name == "ИП Ковальчук А. С."
    assert validate_unp(data.profile.unp) is None
    assert validate_iban(data.profile.iban) is None
    assert data.balance == D("18420.55")
    assert data.opening_balance > 0


def test_unpaid_invoices_match_mockup():
    data = generate()
    assert [i.number for i in data.invoices] == ["№3", "№47", "№9", "№112", "№58"]
    assert sum(i.amount for i in data.invoices) == D("16980.00")
    assert all(i.status == "unpaid" for i in data.invoices)
    assert data.invoices[-1].comment == INJECTION_COMMENT


def test_counterparties():
    data = generate()
    assert len(data.counterparties) == 10
    assert len({c.id for c in data.counterparties}) == 10
    ivanovs = [c for c in data.counterparties if "Иванов" in c.name]
    assert len(ivanovs) == 2
    bad = [c.name for c in data.counterparties if validate_unp(c.unp) is not None]
    assert bad == ["ИП Петров А. А."]  # ровно один намеренно неверный УНП
    assert all(validate_iban(c.iban) is None for c in data.counterparties)
    ids = {c.id for c in data.counterparties}
    assert all(i.counterparty_id in ids for i in data.invoices)


def test_transactions_shape():
    data = generate()
    assert 150 <= len(data.transactions) <= 250
    assert all(PERIOD_START <= t.date <= PERIOD_END for t in data.transactions)
    assert all(t.amount > 0 for t in data.transactions)
    assert all(t.amount == t.amount.quantize(D("0.01")) for t in data.transactions)
    assert len({t.id for t in data.transactions}) == len(data.transactions)
    dates = [t.date for t in data.transactions]
    assert dates == sorted(dates)


def test_logistikpro_history_average_is_3520():
    data = generate()
    amounts = [t.amount for t in data.transactions if t.counterparty_id == "cp_04"]
    assert len(amounts) == 6
    assert sum(amounts) / len(amounts) == D("3520.00")


def test_advertising_in_november():
    data = generate()
    nov_ads = [t for t in data.transactions if t.category == ADS and t.date.month == 11]
    assert sum(t.amount for t in nov_ads) == D("7400.00")


def test_both_directions_and_categories_present():
    data = generate()
    directions = Counter(t.direction for t in data.transactions)
    assert directions["in"] > 50 and directions["out"] > 50
    assert len({t.category for t in data.transactions}) >= 8


def test_all_counterparties_are_individual_entrepreneurs():
    data = generate()
    assert all(c.name.startswith("ИП ") for c in data.counterparties)
    printline = data.counterparty("cp_02")
    assert printline.display == "ИП Лапко Д. Н. «ПринтЛайн»"
    assert data.counterparty("cp_01").display == "ИП Савчук О. В."
