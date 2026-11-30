# Ассистент ИП — VADAROD Hack 2026

AI-агент для бизнес-банка ИП: чат на естественном языке, многошаговые действия через имитацию банковского API,
подтверждение платежей кнопкой и прозрачный ход агента.

- Ветка разработки: `ev1art/mvp`. Продукт только для ИП.
- Правила и контракты: [CLAUDE.md](CLAUDE.md)
- План работ: [ROADMAP.md](ROADMAP.md)
- Макет: [design/mockup.html](design/mockup.html)
- Сценарий демо: [docs/DEMO.md](docs/DEMO.md) · сравнение вариантов: [docs/COMPARE.md](docs/COMPARE.md)

## Структура

```
contracts/   формат событий агент → UI и примеры потоков (fixtures)
libs/ipcore  общие чистые функции: деньги, УНП, IBAN
bank/        mock-банк (FastAPI + SQLite) и генератор демо-данных
agent/       бэкенд агента: guard, расчёты, инструменты, поток событий
web/         фронтенд (React + Vite)
config/      настройки: лимиты, пороги, демо-дата
```

## Запуск одной командой (Docker)

Нужен запущенный Docker Desktop.

```
docker compose up --build
```

- Приложение: http://localhost:5173
- Агент: http://localhost:8000/health
- Mock-банк и его документация: http://localhost:8001/docs

Остановить: `docker compose down`. После этого и нового `up` демо-данные снова исходные.
Сбросить демо без перезапуска: кнопка «Сбросить демо» в интерфейсе или `POST /api/demo/reset`.

## Запуск без Docker

Python 3.12+ и Node 20+. Три терминала из корня репозитория:

```
pip install uv                                                      # один раз
uv sync                                                             # зависимости Python
uv run uvicorn bank.main:create_app --factory --port 8001           # 1. банк
uv run uvicorn agent.app:create_app --factory --port 8000           # 2. агент
cd web && npm install && npm run dev                                # 3. фронт → http://localhost:5173
```

Фронт без бэкенда, на записанных примерах событий: `cd web && npm run dev:mock`.

## Тесты

```
uv run pytest       # банк, агент, guard и расчёты
cd web && npm run build && npm run lint
```
