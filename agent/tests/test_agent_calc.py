from datetime import date
from decimal import Decimal

from agent.calc.anomaly import detect_anomaly
from agent.calc.invoices import Invoice, plan_batch

D = Decimal


def demo_invoices() -> list[Invoice]:
    # Счета из макета, специально перемешаны: подбор обязан сортировать по сроку сам.
    return [
        Invoice("inv_58", "№58", "cp_05", "ИП Жук Е. А. «МедиаКуб»", "Реклама", D("7900.00"), date(2026, 12, 15)),
        Invoice("inv_9", "№9", "cp_03", "ИП Гуринович А. В. «Облако-Хост»", "Хостинг, декабрь", D("320.00"), date(2026, 12, 5)),
        Invoice("inv_3", "№3", "cp_01", "ИП Савчук О. В.", "Аренда офиса, декабрь", D("2400.00"), date(2026, 12, 1)),
        Invoice("inv_112", "№112", "cp_04", "ИП Климович П. С. «ЛогистикПро»", "Доставка, ноябрь", D("4860.00"), date(2026, 12, 8)),
        Invoice("inv_47", "№47", "cp_02", "ИП Лапко Д. Н. «ПринтЛайн»", "Печать каталогов", D("1500.00"), date(2026, 12, 3)),
    ]


# --- эталон сценария «оплати все, оставь ≥ 3000» ---------------------------

def test_batch_reference_scenario():
    plan = plan_batch(demo_invoices(), balance=D("18420.55"), min_balance=D("3000.00"))
    assert plan.available == D("15420.55")
    assert [i.number for i in plan.chosen] == ["№3", "№47", "№9", "№112"]
    assert plan.total == D("9080.00")
    assert plan.balance_after == D("9340.55")
    assert [s.invoice.number for s in plan.skipped] == ["№58"]
    assert plan.skipped[0].reason == "не хватает средств"
    assert plan.shortfall == D("1559.45")


def test_batch_formula_is_explained():
    plan = plan_batch(demo_invoices(), balance=D("18420.55"), min_balance=D("3000.00"))
    text = "\n".join(plan.formula)
    assert "18420.55 − 3000.00 = 15420.55" in text
    assert "№3, №47, №9, №112, №58" in text
    assert "№58" in plan.formula[-1]


def test_batch_everything_fits():
    plan = plan_batch(demo_invoices(), balance=D("30000.00"), min_balance=D("0"))
    assert len(plan.chosen) == 5
    assert plan.total == D("16980.00")
    assert plan.skipped == []
    assert plan.shortfall == D("0.00")


def test_batch_nothing_fits_when_reserve_exceeds_balance():
    plan = plan_batch(demo_invoices(), balance=D("2500.00"), min_balance=D("3000.00"))
    assert plan.available == D("0.00")
    assert plan.chosen == []
    assert plan.total == D("0.00")
    assert plan.balance_after == D("2500.00")


def test_batch_takes_smaller_later_invoice_if_it_fits():
    # 2400 не влезает в 2000, но 1500 и 320 влезают — берём их, порядок по сроку сохраняется.
    plan = plan_batch(demo_invoices(), balance=D("2000.00"), min_balance=D("0"))
    assert [i.number for i in plan.chosen] == ["№47", "№9"]
    assert plan.balance_after == D("180.00")


def test_batch_never_goes_below_min_balance():
    for balance in ["0", "3000", "5320.10", "18420.55", "99999.99"]:
        plan = plan_batch(demo_invoices(), balance=D(balance), min_balance=D("3000.00"))
        assert plan.balance_after >= min(D(balance), D("3000.00"))
        assert plan.total == sum((i.amount for i in plan.chosen), D("0.00"))


# --- аномалии ---------------------------------------------------------------

LOGISTIKPRO_HISTORY = [D(x) for x in ["3400.00", "3650.00", "3480.00", "3600.00", "3390.00", "3600.00"]]


def test_anomaly_logistikpro_plus_38_percent():
    a = detect_anomaly(D("4860.00"), LOGISTIKPRO_HISTORY, threshold=D("0.25"), min_history=3)
    assert a is not None
    assert a.average == D("3520.00")
    assert a.percent == 38
    assert "38%" in a.describe("ИП Климович П. С. «ЛогистикПро»")
    assert "3 520,00" in a.describe("ИП Климович П. С. «ЛогистикПро»")


def test_no_anomaly_below_threshold():
    assert detect_anomaly(D("4000.00"), LOGISTIKPRO_HISTORY, threshold=D("0.25"), min_history=3) is None


def test_no_anomaly_for_lower_amount():
    assert detect_anomaly(D("1000.00"), LOGISTIKPRO_HISTORY, threshold=D("0.25"), min_history=3) is None


def test_no_anomaly_without_enough_history():
    assert detect_anomaly(D("9999.00"), [D("100.00"), D("120.00")], threshold=D("0.25"), min_history=3) is None
