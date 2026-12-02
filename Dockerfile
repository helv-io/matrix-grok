# matrix-nio 0.26's e2e extra uses vodozemac wheels (amd64 and arm64), so the
# image does not compile libolm.
FROM python:3.13-slim AS build

WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY matrix_grok/ ./matrix_grok/
RUN pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.13-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links /wheels matrix-grok \
    && rm -rf /wheels \
    && python -c "import nio, vodozemac"

ENV MATRIX_GROK_DATA=/data
ENV MATRIX_GROK_DOCKER=1
ENV PYTHONUNBUFFERED=1

VOLUME ["/data"]
RUN mkdir -p /data

EXPOSE 29400

# /health is 503 until the first sync succeeds, then 200.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:29400/health', timeout=4)"

CMD ["python", "-m", "matrix_grok"]
