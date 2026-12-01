# pi-dash: small Python image with uv. Dependencies come from uv.lock; runs as a non-root user (10002).
FROM python:3.13-slim

# uv 0.11.x. Move this pin when you upgrade uv on the Mac (uv --version).
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY pidash ./pidash

RUN groupadd --gid 10002 dash \
    && useradd --uid 10002 --gid dash --no-create-home --shell /usr/sbin/nologin dash \
    && mkdir /data && chown dash:dash /data
USER dash

CMD ["python", "-m", "pidash"]
