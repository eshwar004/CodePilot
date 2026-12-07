FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# GitPython shells out to the system Git executable for repository operations.
RUN apt-get update \
    && apt-get install --no-install-recommends -y git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY database ./database
COPY models ./models
COPY migrations ./migrations
COPY alembic.ini ./alembic.ini

RUN mkdir -p /app/repositories \
    && groupadd --system --gid 10001 codepilot \
    && useradd --system --uid 10001 --gid codepilot --home-dir /app codepilot \
    && chown -R codepilot:codepilot /app

USER codepilot
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
