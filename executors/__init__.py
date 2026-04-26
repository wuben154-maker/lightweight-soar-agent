"""【处置Agent·自动化处置】executors 包。"""

from .base import (
    Action,
    ActionType,
    BaseExecutor,
    ExecutionResult,
    ExecutionStatus,
    ExecutorError,
    ExecutorTimeout,
    ImpactAssessment,
    ImpactRecommendation,
    RiskLevel,
)
from .edr import (
    EDRClient,
    EDRExecutor,
    EDRVendor,
    BaseEDRClient,
    GenericEDRClient,
    CrowdStrikeClient,
    SentinelOneClient,
    create_edr_client,
)
from .firewall import (
    FirewallBlockExecutor,
    FirewallClient,
    FirewallVendor,
    BaseFirewallClient,
    FortiGateClient,
    PaloAltoClient,
    create_firewall_client,
)
from .notification import NotificationExecutor, SMTPSender, WeChatSender
from .registry import ExecutorRegistry
from .webhook import HTTPClient, WebhookExecutor

__all__ = [
    "Action",
    "ActionType",
    "BaseExecutor",
    "ExecutionResult",
    "ExecutionStatus",
    "ExecutorError",
    "ExecutorTimeout",
    "ImpactAssessment",
    "ImpactRecommendation",
    "RiskLevel",
    "EDRClient",
    "EDRExecutor",
    "EDRVendor",
    "BaseEDRClient",
    "GenericEDRClient",
    "CrowdStrikeClient",
    "SentinelOneClient",
    "create_edr_client",
    "FirewallBlockExecutor",
    "FirewallClient",
    "FirewallVendor",
    "BaseFirewallClient",
    "FortiGateClient",
    "PaloAltoClient",
    "create_firewall_client",
    "NotificationExecutor",
    "SMTPSender",
    "WeChatSender",
    "ExecutorRegistry",
    "HTTPClient",
    "WebhookExecutor",
]


def build_default_registry() -> ExecutorRegistry:
    """构建默认注册表（用于测试与启动）。生产环境通过依赖注入配置真实 client。"""
    reg = ExecutorRegistry()
    reg.register(FirewallBlockExecutor())
    reg.register(EDRExecutor())
    reg.register(NotificationExecutor())
    reg.register(WebhookExecutor())
    return reg
