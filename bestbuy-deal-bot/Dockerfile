# Playwright's image already carries Chromium plus every system library it needs.
FROM mcr.microsoft.com/playwright/python:v1.45.0-jammy

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DEALBOT_DATA_DIR=/data

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && playwright install chromium

COPY watchlist.example.yml ./
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8080/healthz',timeout=4).status==200 else 1)"

CMD ["dealbot", "serve"]
