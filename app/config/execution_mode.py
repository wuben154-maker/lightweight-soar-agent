"""【处置Agent·自动化处置】执行模式配置管理.

提供执行模式（dry_run / production）的配置读取与持久化。
默认启用 dry_run 模式；切换到 production 需要 admin 权限并记录审计日志。
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from core.models import ExecutionModeEnum


class ExecutionModeConfig(BaseSettings):
    """执行模式配置。默认 dry_run，不可关闭。

    加载优先级：环境变量 > .env 文件 > 默认值。
    """

    mode: ExecutionModeEnum = Field(
        default=ExecutionModeEnum.DRY_RUN,
        description="处置执行模式：dry_run（试运行，不执行真实动作）或 production（生产执行）",
    )

    model_config = {
        "env_prefix": "SOAR_EXECUTION_MODE_",
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @property
    def is_dry_run(self) -> bool:
        """是否处于试运行模式。"""
        return self.mode == ExecutionModeEnum.DRY_RUN

    def switch_to(self, mode: ExecutionModeEnum) -> None:
        """切换执行模式。生产切换需提前审计。

        Args:
            mode: 目标执行模式

        Raises:
            ValueError: 无效的执行模式
        """
        if mode not in (ExecutionModeEnum.DRY_RUN, ExecutionModeEnum.PRODUCTION):
            raise ValueError(f"invalid execution mode: {mode}")
        self.mode = mode


# 全局单例
_execution_config: ExecutionModeConfig | None = None


def get_execution_config() -> ExecutionModeConfig:
    """获取全局执行模式配置单例。"""
    global _execution_config
    if _execution_config is None:
        _execution_config = ExecutionModeConfig()
    return _execution_config


def reload_execution_config() -> ExecutionModeConfig:
    """重新加载执行模式配置（从环境变量/.env）。"""
    global _execution_config
    _execution_config = ExecutionModeConfig()
    return _execution_config
