"""core 核心组件公共导出与便捷装配函数。

业务模块统一从 `core` 包导入所需能力，例如：

```python
from core import get_settings, get_logger, APIResponse, session_scope
```

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.requests import Request

from core.config import Settings, get_settings
from core.db import (
    Base,
    dispose_engine,
    get_engine,
    get_session,
    get_sessionmaker,
    healthcheck,
    refresh_pool_metrics,
    session_scope,
)
from core.exceptions import (
    AuditWriteError,
    BusinessException,
    ConfigMissingError,
    ConnectorOfflineError,
    DatabaseError,
    DenoiseRuleError,
    ErrorCode,
    ExecutorTimeoutError,
    ForbiddenError,
    IncidentCorrelateError,
    IngestParseError,
    InternalError,
    InvalidParamError,
    NormalizeMappingError,
    NotFoundError,
    RateLimitedError,
    ResponseApprovalRequired,
    ResponseExecuteError,
    ResponseRollbackError,
    SOARException,
    SystemException,
    UnauthorizedError,
    default_message,
)
from core.log import (
    get_logger,
    get_trace_id,
    mask_ip,
    mask_mapping,
    mask_username,
    mask_value,
    set_trace_id,
    setup_logging,
)
from core.metrics import REGISTRY, render_metrics
from core.middleware import install_middleware
from core.models import (
    ActionTypeEnum,
    APIResponse,
    ApprovalStatusEnum,
    ApprovalTask,
    AuditRecord,
    DenoiseDecision,
    DenoiseDecisionEnum,
    DeviceTypeEnum,
    ExecutionResult,
    ExecutionStatusEnum,
    ImpactAssessment,
    IncidentStatusEnum,
    NormalizedAlert,
    RawAlert,
    ResponseAction,
    SecurityIncident,
    SeverityEnum,
)

_logger = get_logger(__name__)


# --------------------------------------------------------------------- #
# FastAPI 异常处理器注册（补齐中间件未覆盖的 422 等场景）
# --------------------------------------------------------------------- #
async def _validation_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """将 FastAPI 请求校验异常转为统一响应。"""
    mapped = InvalidParamError(msg="参数校验失败", data={"errors": exc.errors()})
    body = {**mapped.to_dict(), "trace_id": getattr(request.state, "trace_id", None)}
    return JSONResponse(status_code=mapped.http_status, content=body)


async def _soar_handler(request: Request, exc: SOARException) -> JSONResponse:
    """兜底 SOARException 处理（在中间件未捕获的场景生效）。"""
    body = {**exc.to_dict(), "trace_id": getattr(request.state, "trace_id", None)}
    return JSONResponse(status_code=exc.http_status, content=body)


def register_exception_handlers(app: FastAPI) -> None:
    """注册 FastAPI 级别的异常处理器。

    注意：中间件层 `ExceptionHandlingMiddleware` 已统一兜底未处理异常；
    本函数主要补齐 Pydantic 校验异常（422）等由 FastAPI 框架先捕获的场景。
    """
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(SOARException, _soar_handler)
    _logger.debug("exception handlers registered")


__all__ = [
    # config
    "Settings",
    "get_settings",
    # db
    "Base",
    "dispose_engine",
    "get_engine",
    "get_session",
    "get_sessionmaker",
    "healthcheck",
    "refresh_pool_metrics",
    "session_scope",
    # exceptions
    "ErrorCode",
    "default_message",
    "SOARException",
    "BusinessException",
    "SystemException",
    "InvalidParamError",
    "NotFoundError",
    "UnauthorizedError",
    "ForbiddenError",
    "RateLimitedError",
    "IngestParseError",
    "NormalizeMappingError",
    "DenoiseRuleError",
    "IncidentCorrelateError",
    "ResponseApprovalRequired",
    "ResponseExecuteError",
    "ResponseRollbackError",
    "AuditWriteError",
    "ConnectorOfflineError",
    "ExecutorTimeoutError",
    "InternalError",
    "DatabaseError",
    "ConfigMissingError",
    # log
    "setup_logging",
    "get_logger",
    "set_trace_id",
    "get_trace_id",
    "mask_ip",
    "mask_username",
    "mask_value",
    "mask_mapping",
    # metrics
    "REGISTRY",
    "render_metrics",
    # middleware
    "install_middleware",
    "register_exception_handlers",
    # models
    "SeverityEnum",
    "DeviceTypeEnum",
    "IncidentStatusEnum",
    "ApprovalStatusEnum",
    "ActionTypeEnum",
    "ExecutionStatusEnum",
    "DenoiseDecisionEnum",
    "RawAlert",
    "NormalizedAlert",
    "DenoiseDecision",
    "SecurityIncident",
    "ImpactAssessment",
    "ResponseAction",
    "ExecutionResult",
    "ApprovalTask",
    "AuditRecord",
    "APIResponse",
]
