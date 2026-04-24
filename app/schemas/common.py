"""通用 Pydantic 模型：统一响应 `{code, msg, data, trace_id}`。"""

from core.models import APIResponse

__all__ = ["APIResponse"]
