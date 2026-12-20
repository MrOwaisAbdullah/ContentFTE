FROM python:3.13-slim

# uv pinned (":latest" made every rebuild a different toolchain)
COPY --from=ghcr.io/astral-sh/uv:0.6.1 /uv /bin/uv

# pg_dump for scripts/backup_db.py (the compose `jobs` service). It must be at least as new as the server.
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Set up non-root user for Hugging Face Spaces (user ID 1000)
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH"

# Set working directory
WORKDIR /home/user/app
# Owned by `user` so a named volume mounted here is writable (docker-compose.yml).
RUN mkdir -p backups data

# Install EXACTLY what uv.lock pins (the lock is the source of truth; `uv sync` without --frozen could
# silently re-resolve to newer versions at build time). Dev tools are not shipped.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra migrations

# Copy the rest of the project
COPY . .

# Expose Hugging Face's default port
EXPOSE 7860

# Liveness probe (the readiness check with auth/DB detail is /ready)
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD ["/home/user/app/.venv/bin/python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:7860/health', timeout=4).status == 200 else 1)"]

# Run the app with Uvicorn for production
# Settings (all optional): RUN_MIGRATIONS=1 runs `alembic upgrade head` first; WEB_WORKERS (default 2); PORT (7860).
CMD ["sh", "scripts/start_engine.sh"]
