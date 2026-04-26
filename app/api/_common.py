"""API 通用工具：统一响应格式、trace_id、分页、鉴权依赖导出。

所有路由返回结构：{code, msg, data, trace_id}
- code: 0 表示成功，非 0 为业务错误码
- msg: 人类可读消息
- data: 负载
- trace_id: 贯穿请求链路的唯一标识

鉴权依赖由 core.auth 提供（Security Agent 实现）：
- require_auth = get_current_user：任意登录用户
- require_admin：admin 角色
- require_analyst：analyst 或 admin 角色
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import Request

from core.auth import get_current_user, require_admin, require_analyst

# 向后兼容别名：全局路由使用 `Depends(require_auth)`，实际走 core.auth 的 JWT 解析。
require_auth = get_current_user

__all__ = [
    "new_trace_id",
    "get_trace_id",
    "ok",
    "err",
    "paginated",
    "require_auth",
    "require_admin",
    "require_analyst",
    "since_now",
]


def new_trace_id() -> str:
    return uuid.uuid4().hex


def get_trace_id(request: Request) -> str:
    tid = request.headers.get("X-Trace-Id") or getattr(request.state, "trace_id", None)
    if not tid:
        tid = new_trace_id()
        request.state.trace_id = tid
    return tid


def ok(data: Any = None, msg: str = "ok", *, trace_id: str | None = None) -> dict:
    from core.exceptions import ErrorCode

    return {
        "code": int(ErrorCode.SUCCESS),
        "msg": msg,
        "data": data,
        "trace_id": trace_id or new_trace_id(),
    }


def err(code: int, msg: str, *, data: Any = None, trace_id: str | None = None) -> dict:
    return {
        "code": code,
        "msg": msg,
        "data": data,
        "trace_id": trace_id or new_trace_id(),
    }


def paginated(items: list, total: int, page: int, page_size: int) -> dict:
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size if page_size > 0 else 0,
    }


def since_now(seconds: int) -> int:
    return int(time.time()) - seconds
