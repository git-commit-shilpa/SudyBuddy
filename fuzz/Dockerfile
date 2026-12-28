# Isolated image for coverage-guided fuzzing (Atheris). Build context: the repository root.
#   docker build -f fuzz/Dockerfile -t sb-fuzz .
# Used only by .github/workflows/fuzz.yml, which runs it with no network, a read-only filesystem, no capabilities and
# memory / CPU / process limits. It is never published or deployed.
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 fuzz
WORKDIR /work
# The app's runtime dependencies (the same hash-pinned file the production image uses, generated from pixi.lock) plus Atheris.
COPY docker/runtime-requirements.txt /tmp/runtime-requirements.txt
COPY fuzz/requirements.txt /tmp/fuzz-requirements.txt
RUN pip install --no-cache-dir --require-hashes --no-deps -r /tmp/runtime-requirements.txt \
    && pip install --no-cache-dir --require-hashes --no-deps -r /tmp/fuzz-requirements.txt \
    && rm /tmp/runtime-requirements.txt /tmp/fuzz-requirements.txt
# The code under test, plus the sample-document generators that provide seed inputs (no binary files are committed).
COPY backend/app backend/app
COPY backend/tests/__init__.py backend/tests/samples.py backend/tests/media_samples.py backend/tests/
COPY fuzz fuzz
USER fuzz
CMD ["python", "fuzz/run_fuzzers.py"]
