"""全局异常体系与错误码定义。

驾驭工程规范要求：所有异常必须捕获并处理，统一转换为
`{code, msg, data, trace_id}` 响应格式。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from enum import IntEnum
from typing import Any


class ErrorCode(IntEnum):
    """全局错误码枚举。`code=200` 表示成功。"""

    # ---- 通用 10xxxx ----
    SUCCESS = 200
    INVALID_PARAM = 100001
    NOT_FOUND = 100002
    INTERNAL_ERROR = 100003
    RATE_LIMITED = 100004

    # ---- 认证/鉴权 11xxxx ----
    UNAUTHORIZED = 110001
    FORBIDDEN = 110002

    # ---- 采集 20xxxx ----
    INGEST_PARSE_FAIL = 200001
    INGEST_SOURCE_UNKNOWN = 200002

    # ---- 归一 21xxxx ----
    NORMALIZE_MAPPING_MISS = 210001
    NORMALIZE_FIELD_INVALID = 210002

    # ---- 降噪 22xxxx ----
    DENOISE_RULE_INVALID = 220001
    DENOISE_ENGINE_FAIL = 220002

    # ---- 事件 23xxxx ----
    INCIDENT_CORRELATE_FAIL = 230001
    INCIDENT_NOT_FOUND = 230002

    # ---- 处置 24xxxx ----
    RESPONSE_APPROVAL_REQUIRED = 240001
    RESPONSE_EXECUTE_FAIL = 240002
    RESPONSE_ROLLBACK_FAIL = 240003
    RESPONSE_DRY_RUN = 240004

    # ---- 审计 25xxxx ----
    AUDIT_WRITE_FAIL = 250001

    # ---- 连接器 30xxxx ----
    CONNECTOR_OFFLINE = 300001
    CONNECTOR_AUTH_FAIL = 300002

    # ---- 执行器 31xxxx ----
    EXECUTOR_TIMEOUT = 310001
    EXECUTOR_UNSUPPORTED = 310002

    # ---- 数据库 90xxxx ----
    DB_CONN_FAIL = 900001
    DB_QUERY_FAIL = 900002

    # ---- 配置 91xxxx ----
    CONFIG_MISSING = 910001
    CONFIG_INVALID = 910002


_DEFAULT_MESSAGES: dict[int, str] = {
    ErrorCode.SUCCESS: "success",
    ErrorCode.INVALID_PARAM: "参数校验失败",
    ErrorCode.NOT_FOUND: "资源不存在",
    ErrorCode.INTERNAL_ERROR: "服务内部错误",
    ErrorCode.RATE_LIMITED: "请求被限流",
    ErrorCode.UNAUTHORIZED: "未认证或令牌无效",
    ErrorCode.FORBIDDEN: "权限不足",
    ErrorCode.INGEST_PARSE_FAIL: "原始告警解析失败",
    ErrorCode.INGEST_SOURCE_UNKNOWN: "未知告警源",
    ErrorCode.NORMALIZE_MAPPING_MISS: "归一化字段映射缺失",
    ErrorCode.NORMALIZE_FIELD_INVALID: "归一化字段非法",
    ErrorCode.DENOISE_RULE_INVALID: "降噪规则非法",
    ErrorCode.DENOISE_ENGINE_FAIL: "降噪引擎异常",
    ErrorCode.INCIDENT_CORRELATE_FAIL: "事件关联失败",
    ErrorCode.INCIDENT_NOT_FOUND: "安全事件不存在",
    ErrorCode.RESPONSE_APPROVAL_REQUIRED: "该处置动作需审批",
    ErrorCode.RESPONSE_EXECUTE_FAIL: "处置执行失败",
    ErrorCode.RESPONSE_ROLLBACK_FAIL: "处置回滚失败",
    ErrorCode.RESPONSE_DRY_RUN: "试运行模式：仅记录未执行",
    ErrorCode.AUDIT_WRITE_FAIL: "审计日志写入失败",
    ErrorCode.CONNECTOR_OFFLINE: "连接器离线",
    ErrorCode.CONNECTOR_AUTH_FAIL: "连接器认证失败",
    ErrorCode.EXECUTOR_TIMEOUT: "执行器执行超时",
    ErrorCode.EXECUTOR_UNSUPPORTED: "不支持的执行器类型",
    ErrorCode.DB_CONN_FAIL: "数据库连接失败",
    ErrorCode.DB_QUERY_FAIL: "数据库查询失败",
    ErrorCode.CONFIG_MISSING: "关键配置缺失",
    ErrorCode.CONFIG_INVALID: "配置项非法",
}


def default_message(code: int) -> str:
    """根据错误码返回默认提示。"""
    return _DEFAULT_MESSAGES.get(code, "未知错误")


class SOARException(Exception):
    """SOAR 全局异常基类。

    Attributes:
        code: 业务错误码（ErrorCode）。
        msg: 可展示给调用方的提示信息。
        data: 附加诊断信息，可选。
    """

    code: int = ErrorCode.INTERNAL_ERROR
    http_status: int = 500

    def __init__(
        self,
        msg: str | None = None,
        *,
        code: int | None = None,
        data: Any = None,
        http_status: int | None = None,
    ) -> None:
        self.code = int(code) if code is not None else int(self.code)
        self.msg = msg or default_message(self.code)
        self.data = data
        if http_status is not None:
            self.http_status = http_status
        super().__init__(self.msg)

    def to_dict(self) -> dict[str, Any]:
        """转换为统一响应 dict（不含 trace_id，由中间件补齐）。"""
        return {"code": self.code, "msg": self.msg, "data": self.data}


# --------------------------------------------------------------------- #
# 业务异常（可预期 4xx）
# --------------------------------------------------------------------- #
class BusinessException(SOARException):
    """业务异常：由已知校验规则触发。"""

    http_status = 400


class InvalidParamError(BusinessException):
    code = ErrorCode.INVALID_PARAM
    http_status = 422


class NotFoundError(BusinessException):
    code = ErrorCode.NOT_FOUND
    http_status = 404


class UnauthorizedError(BusinessException):
    code = ErrorCode.UNAUTHORIZED
    http_status = 401


class ForbiddenError(BusinessException):
    code = ErrorCode.FORBIDDEN
    http_status = 403


class RateLimitedError(BusinessException):
    code = ErrorCode.RATE_LIMITED
    http_status = 429


class IngestParseError(BusinessException):
    code = ErrorCode.INGEST_PARSE_FAIL
    http_status = 400


class NormalizeMappingError(BusinessException):
    code = ErrorCode.NORMALIZE_MAPPING_MISS
    http_status = 400


class DenoiseRuleError(BusinessException):
    code = ErrorCode.DENOISE_RULE_INVALID
    http_status = 400


class IncidentCorrelateError(BusinessException):
    code = ErrorCode.INCIDENT_CORRELATE_FAIL
    http_status = 500


class ResponseApprovalRequired(BusinessException):
    code = ErrorCode.RESPONSE_APPROVAL_REQUIRED
    http_status = 202


class ResponseExecuteError(BusinessException):
    code = ErrorCode.RESPONSE_EXECUTE_FAIL
    http_status = 500


class ResponseRollbackError(BusinessException):
    code = ErrorCode.RESPONSE_ROLLBACK_FAIL
    http_status = 500


class AuditWriteError(BusinessException):
    code = ErrorCode.AUDIT_WRITE_FAIL
    http_status = 500


class ConnectorOfflineError(BusinessException):
    code = ErrorCode.CONNECTOR_OFFLINE
    http_status = 503


class ExecutorTimeoutError(BusinessException):
    code = ErrorCode.EXECUTOR_TIMEOUT
    http_status = 504


# --------------------------------------------------------------------- #
# 系统异常（不可预期 5xx）
# --------------------------------------------------------------------- #
class SystemException(SOARException):
    """系统异常：未预期的内部错误。"""

    http_status = 500


class InternalError(SystemException):
    code = ErrorCode.INTERNAL_ERROR


class DatabaseError(SystemException):
    code = ErrorCode.DB_CONN_FAIL


class ConfigMissingError(SystemException):
    code = ErrorCode.CONFIG_MISSING


__all__ = [
    "ErrorCode",
    "default_message",
    "SOARException",
    "BusinessException",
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
    "SystemException",
    "InternalError",
    "DatabaseError",
    "ConfigMissingError",
]
