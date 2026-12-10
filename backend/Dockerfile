# Fortunex ERP API — production image (multi-stage, non-root, no build tools at runtime).
FROM python:3.13-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install -r requirements.txt

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.prod PORT=8000
RUN groupadd --system --gid 10001 fx && useradd --system --uid 10001 --gid fx --no-create-home fx
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=fx:fx manage.py ./
COPY --chown=fx:fx config ./config
COPY --chown=fx:fx fortunex ./fortunex
USER fx
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).status == 200 else 1)"
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "4", "--threads", "4", \
     "--worker-class", "gthread", "--timeout", "60", "--graceful-timeout", "30", "--max-requests", "2000", \
     "--max-requests-jitter", "200", "--access-logfile", "-", "--forwarded-allow-ips", "*"]
