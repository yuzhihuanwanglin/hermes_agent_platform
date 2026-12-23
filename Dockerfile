FROM python:3.14-slim

WORKDIR /app
COPY pyproject.toml ./
COPY requirements-lock.txt ./
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" --constraint requirements-lock.txt .

# The API and worker only need to write FILE_STORAGE_ROOT; run as a fixed non-root uid so a
# compromised request handler cannot touch the socket, the mounted workspaces or the host.
ARG HERMES_UID=10001
ARG HERMES_GID=10001
RUN groupadd --system --gid "$HERMES_GID" hermes \
    && useradd --system --uid "$HERMES_UID" --gid "$HERMES_GID" --home-dir /nonexistent --shell /usr/sbin/nologin hermes \
    && mkdir -p /data/files /workspace \
    && chown -R "$HERMES_UID:$HERMES_GID" /data /workspace

USER "$HERMES_UID:$HERMES_GID"

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
