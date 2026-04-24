# 轻量化SOAR+安全告警降噪Agent - 多阶段构建
# 目标镜像 < 500MB，启动时间 < 30s
# 【部署Agent·部署与运维】

# ---------- Stage 1: builder ----------
FROM python:3.10-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY requirements.txt* ./

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# 优先使用 requirements.txt；否则退回 pyproject.toml
RUN if [ -f requirements.txt ]; then \
        pip install --no-cache-dir -r requirements.txt; \
    else \
        pip install --no-cache-dir \
            "fastapi>=0.110" "uvicorn[standard]>=0.27" \
            "sqlalchemy>=2.0" "alembic>=1.13" "psycopg2-binary>=2.9" \
            "pydantic>=2.6" "pydantic-settings>=2.2" \
            "python-jose[cryptography]>=3.3" "passlib[bcrypt]>=1.7" \
            "apscheduler>=3.10" "httpx>=0.27" "python-multipart>=0.0.9" \
            "prometheus-client>=0.20" "structlog>=24.1" \
            "redis>=5.0" "PyYAML>=6.0"; \
    fi

# ---------- Stage 2: runtime ----------
FROM python:3.10-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    TZ=Asia/Shanghai \
    APP_HOME=/app

RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
        tini \
        curl \
        ca-certificates \
        tzdata \
    && ln -sf /usr/share/zoneinfo/${TZ} /etc/localtime \
    && rm -rf /var/lib/apt/lists/*

# 非root运行
RUN groupadd -g 1000 soar && useradd -u 1000 -g soar -m -s /bin/bash soar \
    && mkdir -p /app /var/log/soar-agent /data/archives /data/backups \
    && chown -R soar:soar /app /var/log/soar-agent /data

COPY --from=builder /opt/venv /opt/venv

WORKDIR ${APP_HOME}

# 复制应用代码
COPY --chown=soar:soar app/ ./app/
COPY --chown=soar:soar core/ ./core/
COPY --chown=soar:soar connectors/ ./connectors/
COPY --chown=soar:soar executors/ ./executors/
COPY --chown=soar:soar web/ ./web/
COPY --chown=soar:soar scripts/ ./scripts/
COPY --chown=soar:soar deploy/ ./deploy/
COPY --chown=soar:soar pyproject.toml ./

# 启动入口脚本
COPY --chown=soar:soar deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh \
    && find /app/scripts -name "*.sh" -exec chmod +x {} \;

USER soar

EXPOSE 8000 514/udp

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["api"]
