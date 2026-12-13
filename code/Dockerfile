# The agent as an HTTP service. Build from code/: docker build -t campaign-agent .
# Secrets come only from the environment at run time; none is copied into the image.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.11 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY agent agent
COPY core core
COPY service service
COPY memory memory
COPY budget.py serve.py ./

RUN useradd --uid 10001 --no-create-home agent && mkdir /state && chown agent /state
USER agent

ENV DATASET_DIR=/data SPEND_LEDGER=/state/spend.jsonl SERVICE_TRACES=/state \
    SERVICE_HOST=0.0.0.0 SERVICE_PORT=8080
VOLUME ["/state"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]

CMD ["python", "serve.py"]
