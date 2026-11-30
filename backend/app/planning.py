from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from .agent import DEMO_TAX, tax_mode
from .bank import ACCOUNT, display
from .contracts import AccountRequest


def project(conn, bank, intent):
    if intent == "forecast":
        today = datetime.now(UTC)
        balance = bank.get_balance(AccountRequest(account_id=ACCOUNT))["balance"]
        since = (today - timedelta(days=7)).isoformat()
        recent = conn.execute(
            "SELECT COALESCE(SUM(amount),0) FROM transactions WHERE account_id=? AND date>=?",
            (ACCOUNT, since),
        ).fetchone()[0]
        daily = recent // 7
        projected = [balance + daily * day for day in range(1, 15)]
        gap = next((day for day, amount in enumerate(projected, 1) if amount < 0), None)
        return {
            "text": f"Разрыв возможен через {gap} дн." if gap else "На горизонте 14 дней кассовый разрыв по этой модели не ожидается.",
            "calculation": {"label": "Прогноз на 14 дней", "formula": f"{display(balance)} + ({display(daily)} × 14)",
                            "amount": projected[-1], "note": "Модель продолжает средний чистый поток за последние 7 дней."},
        }
    today = datetime.now(UTC)
    quarter = (today.month - 1) // 3 + 1
    since = today.replace(month=(quarter - 1) * 3 + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
    income, costs = conn.execute(
        """SELECT COALESCE(SUM(CASE WHEN amount>0 THEN amount ELSE 0 END),0),
                  COALESCE(SUM(CASE WHEN amount<0 THEN -amount ELSE 0 END),0)
           FROM transactions WHERE account_id=? AND date>=?""", (ACCOUNT, since.isoformat()),
    ).fetchone()
    mode = tax_mode(conn)
    if intent == "insurance":
        label, base, rate = "Взносы в ФСЗН · демомодель", income, Decimal("0.035")
    else:
        rate, label = DEMO_TAX[mode]
        base = max(0, income - costs) if mode == "demo_profit" else income
    estimate = int((Decimal(base) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {
        "text": f"Расчёт за {quarter}-й квартал {today.year} года.",
        "calculation": {"label": label, "formula": f"{display(base)} × {rate * 100:g}%", "amount": estimate,
                        "note": "Условная ставка симулятора. Результат предназначен для демонстрации."},
    }
