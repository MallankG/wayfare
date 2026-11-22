# One image for the free deploy: API + job worker (RUN_WORKER=1) + optional Discord gateway, sized for 512 MB.
# Build context is services/:  docker build -t wayfare-api services
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright WAYFARE_CACHE=/tmp/wayfare-http.sqlite
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
WORKDIR /app

# Dependencies first (cached until a lockfile changes)
COPY agents/pyproject.toml agents/uv.lock agents/
COPY api/pyproject.toml api/uv.lock api/
COPY discord_gateway/pyproject.toml discord_gateway/uv.lock discord_gateway/
RUN cd api && uv sync --locked --no-dev --no-install-local \
 && cd ../discord_gateway && uv sync --locked --no-dev
# Headless Chromium for PDF export, with its system libraries
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && api/.venv/bin/playwright install --with-deps --only-shell chromium && rm -rf /var/lib/apt/lists/*

COPY agents agents
COPY api api
COPY discord_gateway discord_gateway
RUN cd api && uv sync --locked --no-dev && chmod +x /app/api/start.sh \
 && useradd --create-home wayfare && chown -R wayfare /ms-playwright
USER wayfare
WORKDIR /app/api
# 512 MB settings: worker in-process, no idle DB connections, no WebGL maps in PDFs, fewer malloc arenas
# (glibc's default of 8x cores per process fragments memory with boto3's and Pillow's threads).
ENV RUN_WORKER=1 WORKER_MAX_JOBS=2 TRUST_PROXY=1 PDF_MAPS=0 DB_POOL=off MALLOC_ARENA_MAX=2
EXPOSE 8000
CMD ["/app/api/start.sh"]
