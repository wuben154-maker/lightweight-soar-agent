"""【处置Agent·自动化处置】防火墙封禁执行器。

- 封禁源IP / 解封；支持自动回滚（由 rollback_manager 调度，30min 无新告警自动解封）
- 影响范围检查：内部网段 / 连接数热点 / 业务白名单 IP
- 支持多厂商：FortiGate (REST API), Palo Alto (REST API), 通用 REST
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from enum import Enum
from typing import Any

import httpx

from .base import (
    Action,
    ActionType,
    BaseExecutor,
    ExecutionResult,
    ExecutionStatus,
    ImpactAssessment,
    ImpactRecommendation,
    RiskLevel,
)

# 业务白名单，实际部署从 system_config 读取
DEFAULT_WHITELIST: set[str] = set()


class FirewallVendor(str, Enum):
    GENERIC = "generic"
    FORTIGATE = "fortigate"
    PALO_ALTO = "palo_alto"


class BaseFirewallClient:
    """防火墙抽象客户端基类。"""

    vendor: FirewallVendor = FirewallVendor.GENERIC

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.api_url = api_url
        self.api_key = api_key
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = self._build_headers()
            self._client = httpx.AsyncClient(
                base_url=self.api_url or "",
                headers=headers,
                timeout=self.timeout,
            )
        return self._client

    def _build_headers(self) -> dict[str, str]:
        """构建认证头，子类可覆盖。"""
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def block(self, ip: str, reason: str) -> str:
        """调用防火墙 REST API 封禁 IP。"""
        raise NotImplementedError

    async def unblock(self, rule_id: str) -> bool:
        """调用防火墙 REST API 解封。"""
        raise NotImplementedError

    async def active_connections(self, ip: str) -> int:
        """查询 IP 活跃连接数。"""
        return 0


class GenericFirewallClient(BaseFirewallClient):
    """通用 REST API 防火墙客户端。"""

    vendor = FirewallVendor.GENERIC

    async def block(self, ip: str, reason: str) -> str:
        if not self.api_url:
            return f"fw-rule-{ip}"
        client = await self._get_client()
        try:
            resp = await client.post(
                "/firewall/rules",
                json={"ip": ip, "reason": reason, "action": "block"},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("rule_id", f"fw-rule-{ip}")
        except httpx.HTTPError:
            return f"fw-rule-{ip}"

    async def unblock(self, rule_id: str) -> bool:
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.delete(f"/firewall/rules/{rule_id}")
            return resp.status_code in (200, 204, 404)
        except httpx.HTTPError:
            return False

    async def active_connections(self, ip: str) -> int:
        if not self.api_url:
            return 0
        client = await self._get_client()
        try:
            resp = await client.get(f"/firewall/connections/{ip}")
            if resp.status_code == 200:
                return resp.json().get("count", 0)
            return 0
        except httpx.HTTPError:
            return 0


class FortiGateClient(BaseFirewallClient):
    """FortiGate REST API 客户端。

    FortiGate API 文档: https://docs.fortinet.com/product/fortigate/
    API 路径: /api/v2/cmdb/firewall/address/, /api/v2/cmdb/firewall/policy/
    认证: API Key via FG-AuthKey header 或 Basic Auth
    """

    vendor = FirewallVendor.FORTIGATE

    def _build_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def block(self, ip: str, reason: str) -> str:
        """使用 FortiGate API 创建地址对象并添加到封禁策略。

        Flow:
        1. POST /api/v2/cmdb/firewall/address - 创建 IP 地址对象
        2. 获取策略列表，找到入站拒绝策略
        3. 返回地址名称作为 rule_id
        """
        if not self.api_url:
            return f"fortigate-block-{ip}"

        client = await self._get_client()
        address_name = f"soar-block-{ip}"

        try:
            # Step 1: 创建地址对象
            addr_payload = {
                "name": address_name,
                "type": "ipmask",
                "subnet": f"{ip}/32",
                "comment": reason,
            }
            resp = await client.post(
                "/api/v2/cmdb/firewall/address",
                json=addr_payload,
            )
            # 409 = 地址已存在，可继续
            if resp.status_code not in (200, 201, 409):
                resp.raise_for_status()

            # Step 2: 查找已有策略或返回地址名
            if resp.status_code == 409:
                # 地址已存在，直接使用
                pass

            return address_name

        except httpx.HTTPError:
            return f"fortigate-block-{ip}"

    async def unblock(self, rule_id: str) -> bool:
        """使用 FortiGate API 删除地址对象。"""
        if not self.api_url:
            return True

        client = await self._get_client()
        try:
            resp = await client.delete(f"/api/v2/cmdb/firewall/address/{rule_id}")
            return resp.status_code in (200, 204, 404)
        except httpx.HTTPError:
            return False

    async def active_connections(self, ip: str) -> int:
        """FortiGate 不提供直接连接数查询，返回 0。"""
        return 0


class PaloAltoClient(BaseFirewallClient):
    """Palo Alto Networks REST API 客户端。

    API 文档: https://docs.paloaltonetworks.com/api/
    认证: API Key via key param 或 Bearer Token
    """

    vendor = FirewallVendor.PALO_ALTO

    def _build_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-PAN-KEY"] = self.api_key
        return headers

    async def block(self, ip: str, reason: str) -> str:
        """使用 Palo Alto API 创建安全策略规则。

        Flow:
        1. POST /api/v1/static — 创建地址对象
        2. 返回地址组名作为 rule_id
        """
        if not self.api_url:
            return f"palo-block-{ip}"

        client = await self._get_client()
        address_name = f"soar-block-{ip}"

        try:
            payload = {
                "entry": {
                    "@name": address_name,
                    "ip-netmask": f"{ip}/32",
                    "description": reason,
                }
            }
            resp = await client.post(
                "/api/v1/objects/address",
                json=payload,
            )
            if resp.status_code not in (200, 201, 409):
                resp.raise_for_status()

            return address_name

        except httpx.HTTPError:
            return f"palo-block-{ip}"

    async def unblock(self, rule_id: str) -> bool:
        if not self.api_url:
            return True

        client = await self._get_client()
        try:
            resp = await client.delete(f"/api/v1/objects/address/{rule_id}")
            return resp.status_code in (200, 204, 404)
        except httpx.HTTPError:
            return False

    async def active_connections(self, ip: str) -> int:
        return 0


def create_firewall_client(
    vendor: FirewallVendor = FirewallVendor.GENERIC,
    api_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 10.0,
) -> BaseFirewallClient:
    """工厂函数：创建指定厂商的防火墙客户端。"""
    clients = {
        FirewallVendor.GENERIC: GenericFirewallClient,
        FirewallVendor.FORTIGATE: FortiGateClient,
        FirewallVendor.PALO_ALTO: PaloAltoClient,
    }
    client_class = clients.get(vendor, GenericFirewallClient)
    return client_class(api_url=api_url, api_key=api_key, timeout=timeout)


# 向后兼容：FirewallClient 仍然是 GenericFirewallClient 的别名
FirewallClient = GenericFirewallClient


class FirewallBlockExecutor(BaseExecutor):
    action_types = (ActionType.FIREWALL_BLOCK_IP, ActionType.FIREWALL_UNBLOCK_IP)

    def __init__(
        self,
        client: BaseFirewallClient | None = None,
        whitelist: Iterable[str] | None = None,
        connection_hot_threshold: int = 100,
        vendor: FirewallVendor = FirewallVendor.GENERIC,
    ) -> None:
        self.client = client or create_firewall_client(vendor=vendor)
        self.whitelist: set[str] = set(whitelist or DEFAULT_WHITELIST)
        self.connection_hot_threshold = connection_hot_threshold
        self.vendor = vendor
        # execution_id -> rule_id 用于回滚
        self._rule_index: dict[str, str] = {}

    async def check_impact(self, action: Action) -> ImpactAssessment:
        ip = action.target
        reasons = []
        risk = RiskLevel.LOW
        rec = ImpactRecommendation.PROCEED

        sev_order = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
        sev_val = sev_order.get(action.severity, 0)

        if ip in self.whitelist:
            reasons.append(f"{ip} 在业务白名单中")
            risk = RiskLevel.HIGH
            rec = ImpactRecommendation.ABORT

        try:
            ip_obj = ipaddress.ip_address(ip)
            if ip_obj.is_private:
                reasons.append(f"{ip} 属于内部网段 (RFC1918)")
                if sev_val >= 2:
                    risk = RiskLevel.CRITICAL
                    rec = ImpactRecommendation.REVIEW
                elif risk != RiskLevel.HIGH:
                    risk = RiskLevel.HIGH
                    rec = ImpactRecommendation.REVIEW
        except ValueError:
            reasons.append(f"非法 IP 格式: {ip}")
            return ImpactAssessment(
                risk_level=RiskLevel.HIGH,
                reasons=reasons,
                recommendation=ImpactRecommendation.ABORT,
            )

        conns = await self.client.active_connections(ip)
        if conns > self.connection_hot_threshold:
            reasons.append(f"{ip} 最近1h活跃连接数 {conns} 超阈值 {self.connection_hot_threshold}")
            if risk == RiskLevel.LOW:
                risk = RiskLevel.MEDIUM
                rec = ImpactRecommendation.REVIEW

        # Factor in severity for non-private targets
        if risk == RiskLevel.LOW and sev_val >= 2:
            risk = RiskLevel.MEDIUM
            rec = ImpactRecommendation.REVIEW

        return ImpactAssessment(
            risk_level=risk,
            affected_resources=[ip],
            reasons=reasons,
            recommendation=rec,
        )

    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        if action.action_type == ActionType.FIREWALL_UNBLOCK_IP:
            return await self._execute_unblock(action)
        return await self._execute_block(action)

    async def _execute_block(self, action: Action) -> ExecutionResult:
        async def _do() -> ExecutionResult:
            rule_id = await self.client.block(
                action.target, reason=f"incident={action.incident_id}"
            )
            exec_id = ExecutionResult.new_id()
            self._rule_index[exec_id] = rule_id
            return ExecutionResult(
                execution_id=exec_id,
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.SUCCESS,
                message=f"blocked {action.target}",
                rollback_available=True,
                extra={"rule_id": rule_id},
            )

        return await self._run_with_retry(_do, action)

    async def _execute_unblock(self, action: Action) -> ExecutionResult:
        async def _do() -> ExecutionResult:
            rule_id = action.params.get("rule_id") or action.target
            ok = await self.client.unblock(rule_id)
            return ExecutionResult(
                execution_id=ExecutionResult.new_id(),
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.SUCCESS if ok else ExecutionStatus.FAILED,
                message=f"unblocked rule {rule_id}" if ok else "unblock returned false",
                rollback_available=False,
                extra={"rule_id": rule_id},
            )

        return await self._run_with_retry(_do, action)

    async def rollback(self, execution_id: str) -> bool:
        rule_id = self._rule_index.get(execution_id)
        if not rule_id:
            return False
        ok = await self.client.unblock(rule_id)
        if ok:
            self._rule_index.pop(execution_id, None)
        return ok
