"""事件关联模块。

【降噪Agent·降噪与事件关联】

基于 15 分钟时间窗 + 主机/用户 + 攻击阶段生成 correlation_key，
识别典型攻击链并构造 SecurityIncident。
"""

from app.incident.correlation_engine import CorrelationEngine
from app.incident.schemas import SecurityIncident, AttackChainMatch
from app.incident.service import IncidentService

__all__ = [
    "CorrelationEngine",
    "SecurityIncident",
    "AttackChainMatch",
    "IncidentService",
]
