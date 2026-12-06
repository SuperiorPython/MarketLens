# The MarketLens API. The database is hosted separately (see docs/DEPLOY.md).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MARKETLENS_CACHE_DIR=/tmp/marketlens-cache

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

RUN useradd --create-home app
USER app

# Hosts such as Render provide the port to listen on in $PORT.
CMD ["sh", "-c", "uvicorn marketlens.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
