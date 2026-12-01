# Один образ для mock-банка и агента: uv workspace (libs/ipcore, bank, agent).
# Какой сервис запустить, задаёт command в docker-compose.yml.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    CONFIG_PATH=/app/config/app.toml

RUN pip install --no-cache-dir uv==0.13.10

WORKDIR /app

# Сначала только описания пакетов — слой с зависимостями кешируется между сборками.
COPY pyproject.toml uv.lock ./
COPY libs/ipcore/pyproject.toml libs/ipcore/pyproject.toml
COPY bank/pyproject.toml bank/pyproject.toml
COPY agent/pyproject.toml agent/pyproject.toml
RUN mkdir -p libs/ipcore/src/ipcore bank/src/bank agent/src/agent \
    && touch libs/ipcore/src/ipcore/__init__.py bank/src/bank/__init__.py agent/src/agent/__init__.py \
    && uv sync --frozen --no-dev

COPY config config
COPY contracts/organizer contracts/organizer
COPY libs libs
COPY bank bank
COPY agent agent
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000 8001
