"""全局配置模块。

使用 pydantic-settings 从环境变量 / .env 文件加载所有运行时配置。
严禁在代码中硬编码任何阈值、路径、连接串、密钥。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局运行时配置。

    字段均通过环境变量覆盖，前缀 `SOAR_`。例如：
    `SOAR_DB_DSN=postgresql+asyncpg://user:pwd@host:5432/soar`
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SOAR_",
        case_sensitive=False,
        extra="ignore",
    )

    # --------------------------------------------------------------------- #
    # 应用基础
    # --------------------------------------------------------------------- #
    app_name: str = Field(default="lightweight-soar-agent", description="服务名")
    app_env: Literal["dev", "test", "staging", "prod"] = Field(
        default="dev", description="运行环境"
    )
    app_host: str = Field(default="0.0.0.0", description="HTTP 监听地址")
    app_port: int = Field(default=8000, ge=1, le=65535, description="HTTP 监听端口")
    app_debug: bool = Field(default=False, description="是否开启调试模式")
    api_prefix: str = Field(default="/api/v1", description="API 统一前缀")

    # --------------------------------------------------------------------- #
    # 数据库
    # --------------------------------------------------------------------- #
    db_dsn: PostgresDsn = Field(
        default="postgresql+asyncpg://soar:soar@localhost:5432/soar",  # type: ignore[arg-type]
        description="异步 Postgres DSN，驱动必须为 asyncpg",
    )
    db_pool_size: int = Field(default=5, ge=1, description="连接池最小连接数")
    db_pool_max_overflow: int = Field(
        default=15, ge=0, description="连接池最大溢出（min+overflow=最大20）"
    )
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, description="连接回收时间（秒）")
    db_echo: bool = Field(default=False, description="是否打印 SQL")

    # --------------------------------------------------------------------- #
    # 安全
    # --------------------------------------------------------------------- #
    jwt_secret: str = Field(
        default="please-change-me-in-production",
        description="JWT 签名密钥，生产必须覆盖",
    )
    jwt_algorithm: str = Field(default="HS256", description="JWT 签名算法")
    jwt_expire_minutes: int = Field(default=480, ge=1, description="JWT 过期时间（分钟）")

    # 登录安全阈值（安全Agent 使用，V2 接入 Redis 时保持同名配置即可平滑切换）
    login_max_failures: int = Field(default=5, ge=1, description="同 IP 登录失败锁定阈值（次）")
    login_failure_window_seconds: int = Field(
        default=300, ge=1, description="登录失败计数窗口（秒）"
    )
    rate_limit_per_min: int = Field(default=100, ge=1, description="全局 IP 限流（次/分钟）")
    login_rate_limit_per_min: int = Field(
        default=10, ge=1, description="登录接口 IP 限流（次/分钟）"
    )

    # --------------------------------------------------------------------- #
    # 处置 / 试运行
    # --------------------------------------------------------------------- #
    dry_run: bool = Field(
        default=True,
        description="试运行模式（首次部署默认开启，只记录不执行处置动作）",
    )
    rollback_enabled: bool = Field(default=True, description="自动回滚（强制开启，不可关闭）")
    approval_timeout_minutes: int = Field(default=60, ge=1, description="审批超时时长（分钟）")

    # --------------------------------------------------------------------- #
    # 告警采集
    # --------------------------------------------------------------------- #
    ingest_rate_limit_per_sec: int = Field(default=2000, ge=1, description="每秒最大采集速率")
    ingest_batch_size: int = Field(default=500, ge=1, description="批量写入大小")

    # --------------------------------------------------------------------- #
    # 降噪
    # --------------------------------------------------------------------- #
    denoise_window_seconds: int = Field(default=300, ge=1, description="默认降噪聚合时间窗（秒）")
    denoise_false_positive_threshold: float = Field(
        default=0.8, ge=0.0, le=1.0, description="误报抑制置信度阈值"
    )

    # --------------------------------------------------------------------- #
    # Redis（降噪关联引擎持久化）
    # --------------------------------------------------------------------- #
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis 连接串（关联引擎 drafts 持久化 + 规则热更新监控）",
    )
    redis_max_connections: int = Field(default=20, ge=1, description="Redis 最大连接数")

    # --------------------------------------------------------------------- #
    # 数据保留
    # --------------------------------------------------------------------- #
    retention_raw_days: int = Field(default=30, ge=1, description="原始告警保留天数")
    retention_incident_days: int = Field(default=90, ge=1, description="安全事件保留天数")
    retention_audit_days: int = Field(default=365, ge=1, description="审计日志保留天数")

    # --------------------------------------------------------------------- #
    # 日志
    # --------------------------------------------------------------------- #
    log_level: Literal["DEBUG", "INFO", "WARN", "WARNING", "ERROR"] = Field(
        default="INFO", description="日志级别"
    )
    log_json: bool = Field(default=True, description="是否输出结构化 JSON 日志")

    # --------------------------------------------------------------------- #
    # 指标
    # --------------------------------------------------------------------- #
    metrics_enabled: bool = Field(default=True, description="是否启用 Prometheus 指标")
    metrics_path: str = Field(default="/metrics", description="指标暴露路径")

    # --------------------------------------------------------------------- #
    # CORS
    # --------------------------------------------------------------------- #
    cors_allow_origins: list[str] = Field(default_factory=lambda: ["*"], description="允许的跨域源")

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: str | list[str]) -> list[str]:
        """允许用逗号分隔的字符串配置 CORS 源。"""
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """返回全局 Settings 单例。"""
    return Settings()
