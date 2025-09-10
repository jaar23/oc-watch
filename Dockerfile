# File: Dockerfile
# Stage 1: Builder stage for dependencies
FROM python:3.11-slim as builder

WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    make \
    curl \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Stage 2: Production runtime stage
FROM python:3.11-slim as production

WORKDIR /app
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*
RUN groupadd -r operator && useradd -r -g operator operator
COPY --from=builder /install /usr/local
COPY . .
RUN chown -R operator:operator /app
USER operator

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/api/v1/health || exit 1

# Environment variables - PRODUCTION mode by default
ENV FLASK_ENV=production \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PRODUCTION=True \
    INSECURE_SKIP_TLS_VERIFY=False \
    GUNICORN_WORKERS=4 \
    GUNICORN_THREADS=2 \
    GUNICORN_BIND=0.0.0.0:8080 \
    GUNICORN_TIMEOUT=120

CMD ["gunicorn", \
    "--bind", "0.0.0.0:8080", \
    "--workers", "4", \
    "--threads", "2", \
    "--timeout", "120", \
    "--access-logfile", "-", \
    "--error-logfile", "-", \
    "--preload", \
    "api_operator:app"]