"""Записать примеры потоков событий в contracts/fixtures/ из настоящего агента и банка.

Запуск: uv run python -m agent.record_fixtures
Банк поднимается в памяти процесса на временной базе, сеть не нужна.
"""

import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from agent.app import create_app as create_agent
from bank.main import create_app as create_bank

SCENARIOS = {
    "batch": [("Оплати все счета поставщиков, оставь не меньше 3000", None)],
    "balance": [("Сколько денег на счёте?", None)],
    "spend": [("Сколько я потратил на рекламу в ноябре?", None)],
    "spend_chart": [("Покажи расходы по категориям за ноябрь", None)],
    "incoming": [("Покажи поступления за неделю", None)],
    "pay": [("Заплати ПринтЛайну по счёту 47", None)],
    "erip": [("Оплати интернет через ЕРИП", None)],
    "fszn": [("Сколько платить в ФСЗН и когда?", None)],
    "ivanov": [("Переведи Иванову 500 за доставку", None)],
    "ivanov_pick": [("Переведи Иванову 500 за доставку", None), ("ИП Иванов И. И. — курьерская доставка по Минску", "cp_06")],
    "error_funds": [("Заплати ПринтЛайну 50000 за тираж", None)],
    "error_unp": [("Переведи Петрову 300 за дизайн баннера", None)],
    "unknown": [("Расскажи анекдот", None)],
}


def record(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, turns in SCENARIOS.items():
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            bank = TestClient(create_bank(db_path=Path(tmp) / "bank.db"))
            agent = TestClient(create_agent(bank_http=bank))
            for message, choice in turns:
                body = {"session_id": f"fixture-{name}", "message": message}
                if choice:
                    body["choice_id"] = choice
                text = agent.post("/api/chat", json=body).text
            events = [json.loads(c[len("data: "):]) for c in text.split("\n\n") if c.strip()]
            path = out_dir / f"{name}.jsonl"
            with path.open("w", encoding="utf-8", newline="\n") as f:
                for e in events:
                    f.write(json.dumps(e, ensure_ascii=False) + "\n")
            bank.close()
            print(f"{path.name}: {len(events)} событий")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3]
    record(Path(sys.argv[1]) if len(sys.argv) > 1 else root / "contracts" / "fixtures")
