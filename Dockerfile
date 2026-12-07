# --- build the web UI ---
FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- run API + built UI on one port ---
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STUDYBUDDY_DATA_DIR=/data STUDYBUDDY_FRONTEND_DIST=/app/frontend/dist
# Security: upgrade libzstd1 to the Debian 13 fix for CVE-2026-124851 (>= 1.5.7+dfsg-1+deb13u1), and OpenSSL to the
# fix for CVE-2026-107494 and CVE-2026-124709 (>= 3.5.10-1~deb13u1); the python:3.12-slim base image still ships the
# vulnerable builds.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade libzstd1 libssl3t64 openssl openssl-provider-legacy \
    && rm -rf /var/lib/apt/lists/*
# Build stage tooling: the base image's pip (25.0.1) has known advisories, so install a hash-pinned, patched pip
# (docker/pip-bootstrap/requirements.txt) and fail the build if the installed version is not the one pinned there.
# pip is removed again below, after the application is installed: the running container does not need it.
COPY docker/pip-bootstrap/requirements.txt /tmp/docker-requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/docker-requirements.txt \
    && want="$(sed -n 's/^pip==\([0-9.]*\).*/\1/p' /tmp/docker-requirements.txt)" \
    && test -n "$want" && test "$(python -m pip --version | cut -d' ' -f2)" = "$want" \
    && rm /tmp/docker-requirements.txt
RUN useradd --create-home --uid 10001 app && mkdir /data && chown app /data
# Runtime dependencies: exactly the hash-pinned set generated from pixi.lock (scripts/export_requirements.py; `pixi run check-sync`
# fails if it is stale). pip refuses any file whose hash is not listed and installs nothing else. The application itself is not
# pip-installed: it runs from source in /app/backend (the working directory), which is how it was already being imported.
COPY docker/runtime-requirements.txt /tmp/runtime-requirements.txt
RUN pip install --no-cache-dir --require-hashes --no-deps -r /tmp/runtime-requirements.txt \
    && rm /tmp/runtime-requirements.txt
WORKDIR /app
COPY backend/app backend/app
# Security: remove pip from the final image. Nothing at run time imports or calls it (checked for the app and for all of
# its runtime dependencies), and pip 26.x bundles an SBOM that makes scanners report its vendored libraries. ensurepip is
# removed too: its bundled wheel is the vulnerable pip 25.0.1 and could be used to put pip back. CI verifies the result.
RUN python -m pip uninstall -y pip \
    && rm -rf "$(python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')/ensurepip"
COPY --from=web /app/frontend/dist frontend/dist
USER app
WORKDIR /app/backend
EXPOSE 8000
VOLUME /data
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/v1/health')"
# Ollama runs on the host: reach it via host.docker.internal (set in docker-compose.yml)
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
