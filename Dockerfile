FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md alembic.ini ./
COPY src ./src
COPY migrations ./migrations
RUN pip install --upgrade pip && pip install '.[postgres]'

RUN mkdir -p /app/data

RUN useradd --create-home --uid 1000 hunter \
    && chown -R hunter:hunter /app
USER hunter

CMD ["hunter-bot"]
