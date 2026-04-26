"""【处置Agent·自动化处置】配置模块。

导出执行模式配置。
"""

from .execution_mode import (
    ExecutionModeConfig,
    get_execution_config,
    reload_execution_config,
)

__all__ = [
    "ExecutionModeConfig",
    "get_execution_config",
    "reload_execution_config",
]
