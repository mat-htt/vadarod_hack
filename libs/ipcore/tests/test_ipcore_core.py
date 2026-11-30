from decimal import Decimal

import pytest

from ipcore.iban import format_iban, make_iban, validate_iban
from ipcore.money import fmt_byn, money, to_str
from ipcore.unp import make_unp, validate_unp

NBSP = " "


# --- деньги ---------------------------------------------------------------

def test_money_from_string_and_int():
    assert money("2400") == Decimal("2400.00")
    assert money("18420.55") == Decimal("18420.55")
    assert money(15) == Decimal("15.00")


def test_money_rounds_half_up():
    assert money("0.005") == Decimal("0.01")


def test_money_rejects_float_and_garbage():
    with pytest.raises(TypeError):
        money(0.1)
    with pytest.raises(ValueError):
        money("сто")


def test_to_str_always_two_digits():
    assert to_str(Decimal("9080")) == "9080.00"


def test_fmt_byn_groups_thousands():
    assert fmt_byn(Decimal("18420.55")) == f"18{NBSP}420,55{NBSP}BYN"
    assert fmt_byn(Decimal("320"), currency=False) == "320,00"
    assert fmt_byn(Decimal("-1559.45"), currency=False) == f"−1{NBSP}559,45"


# --- УНП ------------------------------------------------------------------

@pytest.mark.parametrize("unp", ["200988541", "191234563", "УНП 200988541", "MA1953684", "МА1953684"])
def test_valid_unp(unp):
    assert validate_unp(unp) is None


@pytest.mark.parametrize(
    "unp, reason",
    [
        ("191234567", "контрольная"),
        ("200988542", "контрольная"),
        ("12345678", "9 знаков"),
        ("1234567890", "9 знаков"),
        ("891234563", "первый знак"),
        ("19123456X", "формат"),
    ],
)
def test_invalid_unp(unp, reason):
    result = validate_unp(unp)
    assert result is not None and reason in result


def test_make_unp_produces_valid_numbers():
    assert make_unp("19123456") == "191234563"
    made = [make_unp(f"{n:08d}") for n in range(10000000, 10000200)]
    assert all(validate_unp(u) is None for u in made if u is not None)


# --- IBAN -----------------------------------------------------------------

def test_make_iban_is_valid_by():
    iban = make_iban("BY", "DEMO30120000000004281937")
    assert len(iban) == 28
    assert validate_iban(iban) is None


def test_iban_with_spaces_is_accepted():
    iban = make_iban("BY", "DEMO30120000000004281937")
    assert validate_iban(format_iban(iban)) is None
    assert format_iban(iban).count(" ") == 6


@pytest.mark.parametrize(
    "iban, reason",
    [
        ("BY00DEMO30120000000004281937", "контрольные"),
        ("BY20DEMO3012000000000428193", "28 символов"),
        ("DE89370400440532013000", "BY"),
        ("BY201234301200000000042819AB", "формат"),
    ],
)
def test_invalid_iban(iban, reason):
    result = validate_iban(iban)
    assert result is not None and reason in result


def test_iban_single_digit_change_is_detected():
    iban = make_iban("BY", "DEMO30120000000004281937")
    broken = iban[:-1] + ("0" if iban[-1] != "0" else "1")
    assert validate_iban(broken) is not None
