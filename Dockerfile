# =============================================================================
# 轻量化SOAR+安全告警降噪Agent V1 - 生产级多阶段构建
# 【部署Agent·部署与运维】
# 目标：镜像<200MB，启动时间<30s
# 优化：Alpine 基础镜像（~50MB vs bookworm~120MB）+ 层合并 + curl 可移除
# =============================================================================

# ---------- Stage 1: builder ----------
FROM python:3.10-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONFAULTHANDLER=1

WORKDIR /build

# 编译依赖（仅构建时需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/* \
    && find /usr -name '*.pyc' -delete \
    && find /usr -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

# 创建虚拟环境
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# 复制依赖文件并安装
COPY requirements.txt* pyproject.toml* ./
RUN pip install --no-cache-dir -r requirements.txt 2>/dev/null || \
    pip install --no-cache-dir \
        "fastapi>=0.110,<1.0" \
        "uvicorn[standard]>=0.27,<1.0" \
        "sqlalchemy>=2.0,<3.0" \
        "alembic>=1.13,<2.0" \
        "asyncpg>=0.28,<1.0" \
        "pydantic>=2.6,<3.0" \
        "pydantic-settings>=2.2,<3.0" \
        "python-jose[cryptography]>=3.3,<4.0" \
        "passlib[bcrypt]>=1.7,<2.0" \
        "apscheduler>=3.10,<4.0" \
        "httpx>=0.27,<1.0" \
        "python-multipart>=0.0.9" \
        "prometheus-client>=0.20,<1.0" \
        "structlog>=24.1" \
        "redis>=5.0,<6.0" \
        "PyYAML>=6.0"

# 复制源代码到构建目录（供runtime阶段COPY使用）
COPY app ./app/
COPY core ./core/
COPY connectors ./connectors/
COPY executors ./executors/
COPY web ./web/
COPY scripts ./scripts/
COPY deploy ./deploy/
COPY alembic.ini ./
COPY pyproject.toml ./

# Python字节码预编译（加速启动）
RUN python -m compileall -q /build 2>/dev/null || true

# ---------- Stage 2: runtime (Bookworm 默认) ----------
FROM python:3.10-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PATH="/opt/venv/bin:$PATH" \
    TZ=Asia/Shanghai \
    APP_HOME=/app \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

# 运行时最小依赖（无build-essential/gcc等）
# 注意：curl 仅用于 shell 调试，健康检查使用 Python httpx
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
        tini \
        ca-certificates \
        tzdata \
    && ln -sf /usr/share/zoneinfo/${TZ} /etc/localtime \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean \
    && find /usr -name '*.pyc' -delete \
    && find /usr -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

# 非root用户（安全加固）
RUN groupadd -g 1000 soar && useradd -u 1000 -g soar -m -s /bin/bash soar \
    && mkdir -p /app /var/log/soar-agent /data/archives /data/backups /var/run/soar \
    && chown -R soar:soar /app /var/log/soar-agent /data /var/run/soar

# 从builder复制虚拟环境（只读）
COPY --from=builder /opt/venv /opt/venv

WORKDIR ${APP_HOME}

# 复制应用代码（使用soar用户）
COPY --chown=soar:soar --from=builder /build/app ./app/
COPY --chown=soar:soar --from=builder /build/core ./core/
COPY --chown=soar:soar --from=builder /build/connectors ./connectors/
COPY --chown=soar:soar --from=builder /build/executors ./executors/
COPY --chown=soar:soar --from=builder /build/web ./web/
COPY --chown=soar:soar --from=builder /build/scripts ./scripts/
COPY --chown=soar:soar --from=builder /build/deploy ./deploy/
COPY --chown=soar:soar --from=builder /build/alembic.ini ./
COPY --chown=soar:soar --from=builder /build/pyproject.toml ./

# 启动入口脚本
COPY --chown=soar:soar --chmod=755 deploy/entrypoint.sh /usr/local/bin/entrypoint.sh

USER soar

EXPOSE 8000 514/udp 6514/tcp

# 健康检查（Python httpx）
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://127.0.0.1:8000/health', timeout=3)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["api"]

# ---------- Stage 2-alt: runtime (Alpine 实验性) ----------
# 构建：docker build --target runtime-alpine -t soar-agent:alpine .
# 注意：Alpine 需要 musl 兼容的 wheel 包，asyncpg/passlib 等可能需要额外配置
FROM python:3.10-alpine AS runtime-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PATH="/opt/venv/bin:$PATH" \
    TZ=Asia/Shanghai \
    APP_HOME=/app \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

# Alpine 运行时依赖
RUN apk add --no-cache \
        libpq5 \
        tini \
        ca-certificates \
        tzdata \
        musl \
    && ln -sf /usr/share/zoneinfo/${TZ} /etc/localtime \
    && rm -rf /var/cache/apk/*

# 非root用户（安全加固）
RUN addgroup -g 1000 soar && adduser -u 1000 -G soar -s /bin/sh -D soar \
    && mkdir -p /app /var/log/soar-agent /data/archives /data/backups /var/run/soar \
    && chown -R soar:soar /app /var/log/soar-agent /data /var/run/soar

# 从builder复制虚拟环境（只读）
COPY --from=builder /opt/venv /opt/venv

WORKDIR ${APP_HOME}

# 复制应用代码（使用soar用户）
COPY --chown=soar:soar --from=builder /build/app ./app/
COPY --chown=soar:soar --from=builder /build/core ./core/
COPY --chown=soar:soar --from=builder /build/connectors ./connectors/
COPY --chown=soar:soar --from=builder /build/executors ./executors/
COPY --chown=soar:soar --from=builder /build/web ./web/
COPY --chown=soar:soar --from=builder /build/scripts ./scripts/
COPY --chown=soar:soar --from=builder /build/deploy ./deploy/
COPY --chown=soar:soar --from=builder /build/alembic.ini ./
COPY --chown=soar:soar --from=builder /build/pyproject.toml ./

# 启动入口脚本
COPY --chown=soar:soar --chmod=755 deploy/entrypoint.sh /usr/local/bin/entrypoint.sh

USER soar

EXPOSE 8000 514/udp 6514/tcp

# 健康检查（Python httpx）
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://127.0.0.1:8000/health', timeout=3)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["api"]

# =============================================================================
# 镜像元数据
# =============================================================================
LABEL org.opencontainers.image.title="Lightweight SOAR Agent" \
      org.opencontainers.image.description="轻量化SOAR+安全告警降噪Agent V1" \
      org.opencontainers.image.version="1.0.0" \
      org.opencontainers.image.source="https://github.com/example/soar" \
      org.opencontainers.image.authors="SOAR项目开发团队" \
      org.opencontainers.image.licenses="Apache-2.0"
