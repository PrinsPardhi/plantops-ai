# One image for the API, the worker and the database migrations. Only the command differs.
FROM python:3.12.16-slim-bookworm AS packages
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12.16-slim-bookworm
ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLANTOPS_MODEL_CACHE_FOLDER=/models \
    HF_HOME=/models/huggingface
# An attacker who gets into the process should not be root.
RUN useradd --system --uid 10001 --no-create-home plantops \
    && mkdir /models && chown plantops /models
WORKDIR /srv/backend
COPY --from=packages /venv /venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER plantops
EXPOSE 8000
# The proxy is the only one that can reach this port, so its X-Forwarded-For header is trusted.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
