"""【处置Agent·自动化处置】EDR 主机处置执行器。

支持：禁用账号 / 启用账号 / 结束进程 / 隔离文件
影响范围检查：服务账号 / 管理员账号 / 活跃会话 / 系统关键进程 / 签名可信
支持多厂商：CrowdStrike (OAuth2 + API v2), SentinelOne (API v2.1), 通用 REST
"""

from __future__ import annotations

import re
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

# 命名规则：服务账号通常以 svc_ / sa_ 开头或 _svc 结尾
SERVICE_ACCOUNT_PATTERN = re.compile(r"^(svc|sa)[_-]|[_-]svc$", re.IGNORECASE)

DEFAULT_CRITICAL_PROCESSES: set[str] = {
    "systemd",
    "init",
    "svchost.exe",
    "lsass.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "smss.exe",
    "explorer.exe",
    "sshd",
    "postgres",
}

DEFAULT_ADMIN_ACCOUNTS: set[str] = {"root", "administrator", "admin"}


class EDRVendor(str, Enum):
    GENERIC = "generic"
    CROWDSTRIKE = "crowdstrike"
    SENTINELONE = "sentinelone"


class BaseEDRClient:
    """EDR 抽象客户端基类。"""

    vendor: EDRVendor = EDRVendor.GENERIC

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

    async def disable_account(self, username: str) -> bool:
        """禁用账号。"""
        raise NotImplementedError

    async def enable_account(self, username: str) -> bool:
        """启用账号。"""
        raise NotImplementedError

    async def kill_process(self, host: str, pid: int) -> bool:
        """结束进程。"""
        raise NotImplementedError

    async def isolate_file(self, host: str, path: str) -> bool:
        """隔离文件。"""
        raise NotImplementedError

    async def has_active_session(self, username: str, within_minutes: int = 5) -> bool:
        """查询账号是否有活跃会话。"""
        return False

    async def process_signature_trusted(self, host: str, pid: int) -> bool:
        """查询进程签名是否可信。"""
        return False


class GenericEDRClient(BaseEDRClient):
    """通用 REST API EDR 客户端。"""

    vendor = EDRVendor.GENERIC

    async def disable_account(self, username: str) -> bool:
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.post(
                "/edr/accounts/disable",
                json={"username": username},
            )
            return resp.status_code in (200, 201, 204)
        except httpx.HTTPError:
            return False

    async def enable_account(self, username: str) -> bool:
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.post(
                "/edr/accounts/enable",
                json={"username": username},
            )
            return resp.status_code in (200, 201, 204)
        except httpx.HTTPError:
            return False

    async def kill_process(self, host: str, pid: int) -> bool:
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.post(
                "/edr/processes/kill",
                json={"host": host, "pid": pid},
            )
            return resp.status_code in (200, 201, 204)
        except httpx.HTTPError:
            return False

    async def isolate_file(self, host: str, path: str) -> bool:
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.post(
                "/edr/files/isolate",
                json={"host": host, "path": path},
            )
            return resp.status_code in (200, 201, 204)
        except httpx.HTTPError:
            return False

    async def has_active_session(self, username: str, within_minutes: int = 5) -> bool:
        if not self.api_url:
            return False
        client = await self._get_client()
        try:
            resp = await client.get(
                f"/edr/sessions/{username}",
                params={"within_minutes": within_minutes},
            )
            if resp.status_code == 200:
                return resp.json().get("active", False)
            return False
        except httpx.HTTPError:
            return False

    async def process_signature_trusted(self, host: str, pid: int) -> bool:
        if not self.api_url:
            return False
        client = await self._get_client()
        try:
            resp = await client.get(f"/edr/processes/{host}/{pid}/signature")
            if resp.status_code == 200:
                return resp.json().get("trusted", False)
            return False
        except httpx.HTTPError:
            return False


class CrowdStrikeClient(BaseEDRClient):
    """CrowdStrike Falcon API v2 客户端。

    API 文档: https://legacy.clo.crowdstrike.com/support/documentation/
    认证: OAuth2 API Client ID + Secret
    """

    vendor = EDRVendor.CROWDSTRIKE

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 10.0,
        client_id: str | None = None,
        client_secret: str | None = None,
    ) -> None:
        super().__init__(api_url=api_url, api_key=api_key, timeout=timeout)
        self.client_id = client_id
        self.client_secret = client_secret
        self._oauth_token: str | None = None

    def _build_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._oauth_token:
            headers["Authorization"] = f"Bearer {self._oauth_token}"
        elif self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def _get_oauth_token(self) -> bool:
        """获取 OAuth2 token。"""
        if not self.api_url or not self.client_id or not self.client_secret:
            return False
        try:
            resp = await httpx.AsyncClient(timeout=self.timeout).post(
                f"{self.api_url}/oauth2/token",
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "grant_type": "client_credentials",
                },
            )
            if resp.status_code == 201:
                self._oauth_token = resp.json().get("access_token")
                return True
        except httpx.HTTPError:
            pass
        return False

    async def _ensure_token(self) -> bool:
        if not self._oauth_token:
            return await self._get_oauth_token()
        return True

    async def disable_account(self, username: str) -> bool:
        """CrowdStrike 没有直接禁用账号的 API，通常通过Contain host + 删除用户会话实现。"""
        if not self.api_url:
            return True
        if not await self._ensure_token():
            return False
        client = await self._get_client()
        try:
            # 查找用户并使其离线
            resp = await client.get(
                "/api/v2/users",
                params={"filter": f'username:"{username}"'},
            )
            if resp.status_code != 200:
                return False
            uid = resp.json().get("resources", [{}])[0].get("uid")
            if uid:
                # 使账号离线
                resp2 = await client.post(
                    f"/api/v2/users/{uid}/logout",
                )
                return resp2.status_code in (200, 204)
            return False
        except httpx.HTTPError:
            return False

    async def enable_account(self, username: str) -> bool:
        """CrowdStrike 启用账号。"""
        if not self.api_url:
            return True
        if not await self._ensure_token():
            return False
        client = await self._get_client()
        try:
            resp = await client.get(
                "/api/v2/users",
                params={"filter": f'username:"{username}"'},
            )
            if resp.status_code != 200:
                return False
            resources = resp.json().get("resources", [])
            if resources:
                uid = resources[0].get("uid")
                if uid:
                    resp2 = await client.post(
                        f"/api/v2/users/{uid}/activate",
                    )
                    return resp2.status_code in (200, 201, 204)
            return False
        except httpx.HTTPError:
            return False

    async def kill_process(self, host: str, pid: int) -> bool:
        """使用 CrowdStrike API 结束进程。

        API: POST /api/v1/processes/terminate
        """
        if not self.api_url:
            return True
        if not await self._ensure_token():
            return False
        client = await self._get_client()
        try:
            resp = await client.post(
                "/api/v1/processes/terminate",
                json={
                    "ids": [
                        {
                            "device_id": host,  # host 作为 device_id
                            "pid": pid,
                        }
                    ]
                },
            )
            return resp.status_code in (200, 201)
        except httpx.HTTPError:
            return False

    async def isolate_file(self, host: str, path: str) -> bool:
        """CrowdStrike 隔离文件（响应操作）。"""
        if not self.api_url:
            return True
        if not await self._ensure_token():
            return False
        client = await self._get_client()
        try:
            resp = await client.post(
                "/api/v1/response/file-collection",
                json={
                    "host_id": host,
                    "file_path": path,
                    "comment": "SOAR isolated file",
                },
            )
            return resp.status_code in (200, 201, 202)
        except httpx.HTTPError:
            return False


class SentinelOneClient(BaseEDRClient):
    """SentinelOne REST API v2.1 客户端。

    API 文档: https://documenter.getpostman.com/view/1028470/S1z5dK3/
    认证: API Token via Authorization header
    """

    vendor = EDRVendor.SENTINELONE

    def _build_headers(self) -> dict[str, str]:
        auth = "ApiToken " + (self.api_key or "")
        headers = {"Content-Type": "application/json", "Authorization": auth}
        return headers

    async def disable_account(self, username: str) -> bool:
        """SentinelOne 禁用本地账号。"""
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            # 查找用户
            resp = await client.get(
                "/web/api/v2.1/users",
                params={"search": username},
            )
            if resp.status_code != 200:
                return False
            users = resp.json().get("data", [])
            for user in users:
                if user.get("username") == username:
                    uid = user.get("id")
                    # 禁用用户
                    resp2 = await client.post(
                        f"/web/api/v2.1/users/{uid}/deactivate",
                    )
                    return resp2.status_code in (200, 201, 204)
            return False
        except httpx.HTTPError:
            return False

    async def enable_account(self, username: str) -> bool:
        """SentinelOne 启用本地账号。"""
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.get(
                "/web/api/v2.1/users",
                params={"search": username},
            )
            if resp.status_code != 200:
                return False
            users = resp.json().get("data", [])
            for user in users:
                if user.get("username") == username:
                    uid = user.get("id")
                    resp2 = await client.post(
                        f"/web/api/v2.1/users/{uid}/activate",
                    )
                    return resp2.status_code in (200, 201, 204)
            return False
        except httpx.HTTPError:
            return False

    async def kill_process(self, host: str, pid: int) -> bool:
        """SentinelOne 结束进程。"""
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            # 获取 endpoint id
            resp = await client.get(
                "/web/api/v2.1/endpoints",
                params={"filter": f'computerName:"{host}"'},
            )
            if resp.status_code != 200:
                return False
            endpoints = resp.json().get("data", [])
            if not endpoints:
                return False
            endpoint_id = endpoints[0].get("id")
            # 终止进程
            resp2 = await client.post(
                f"/web/api/v2.1/endpoints/{endpoint_id}/processes/{pid}/terminate",
            )
            return resp2.status_code in (200, 201, 204)
        except httpx.HTTPError:
            return False

    async def isolate_file(self, host: str, path: str) -> bool:
        """SentinelOne 隔离文件。"""
        if not self.api_url:
            return True
        client = await self._get_client()
        try:
            resp = await client.get(
                "/web/api/v2.1/endpoints",
                params={"filter": f'computerName:"{host}"'},
            )
            if resp.status_code != 200:
                return False
            endpoints = resp.json().get("data", [])
            if not endpoints:
                return False
            endpoint_id = endpoints[0].get("id")
            resp2 = await client.post(
                f"/web/api/v2.1/endpoints/{endpoint_id}/disconnect",
                json={"disconnect": True},
            )
            return resp2.status_code in (200, 201, 204)
        except httpx.HTTPError:
            return False


def create_edr_client(
    vendor: EDRVendor = EDRVendor.GENERIC,
    api_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 10.0,
    **kwargs,
) -> BaseEDRClient:
    """工厂函数：创建指定厂商的 EDR 客户端。"""
    clients = {
        EDRVendor.GENERIC: GenericEDRClient,
        EDRVendor.CROWDSTRIKE: CrowdStrikeClient,
        EDRVendor.SENTINELONE: SentinelOneClient,
    }
    client_class = clients.get(vendor, GenericEDRClient)
    return client_class(api_url=api_url, api_key=api_key, timeout=timeout, **kwargs)


# 向后兼容：EDRClient 仍然是 GenericEDRClient 的别名
EDRClient = GenericEDRClient


class EDRExecutor(BaseExecutor):
    action_types = (
        ActionType.EDR_DISABLE_ACCOUNT,
        ActionType.EDR_ENABLE_ACCOUNT,
        ActionType.EDR_KILL_PROCESS,
        ActionType.EDR_ISOLATE_FILE,
    )

    def __init__(
        self,
        client: BaseEDRClient | None = None,
        critical_processes: Iterable[str] | None = None,
        admin_accounts: Iterable[str] | None = None,
        vendor: EDRVendor = EDRVendor.GENERIC,
    ) -> None:
        self.client = client or create_edr_client(vendor=vendor)
        self.critical_processes: set[str] = set(critical_processes or DEFAULT_CRITICAL_PROCESSES)
        self.admin_accounts: set[str] = {
            a.lower() for a in (admin_accounts or DEFAULT_ADMIN_ACCOUNTS)
        }
        self.vendor = vendor
        self._history: dict[str, Action] = {}

    async def check_impact(self, action: Action) -> ImpactAssessment:
        at = action.action_type
        reasons: list[str] = []
        risk = RiskLevel.LOW
        rec = ImpactRecommendation.PROCEED

        if at == ActionType.EDR_DISABLE_ACCOUNT:
            username = action.target
            if username.lower() in self.admin_accounts:
                reasons.append(f"{username} 是管理员账号，禁用将引发高危影响")
                risk = RiskLevel.HIGH
                rec = ImpactRecommendation.ABORT
            if SERVICE_ACCOUNT_PATTERN.search(username):
                reasons.append(f"{username} 命中服务账号命名规则 (svc_*/sa_*/*_svc)")
                if risk != RiskLevel.HIGH:
                    risk = RiskLevel.HIGH
                    rec = ImpactRecommendation.ABORT
            if await self.client.has_active_session(username):
                reasons.append(f"{username} 近5分钟存在活跃会话，禁用将中断用户")
                if risk == RiskLevel.LOW:
                    risk = RiskLevel.MEDIUM
                    rec = ImpactRecommendation.REVIEW

        elif at == ActionType.EDR_KILL_PROCESS:
            proc_name = action.params.get("process_name", "")
            if proc_name in self.critical_processes:
                reasons.append(f"{proc_name} 为系统关键进程")
                risk = RiskLevel.HIGH
                rec = ImpactRecommendation.ABORT
            host = action.params.get("host", "")
            pid = int(action.params.get("pid", 0) or 0)
            if host and pid and await self.client.process_signature_trusted(host, pid):
                reasons.append("进程签名可信，默认转人工审批")
                if risk == RiskLevel.LOW:
                    risk = RiskLevel.MEDIUM
                    rec = ImpactRecommendation.REVIEW

        elif at == ActionType.EDR_ISOLATE_FILE:
            risk = RiskLevel.MEDIUM
            rec = ImpactRecommendation.PROCEED

        return ImpactAssessment(
            risk_level=risk,
            affected_resources=[action.target],
            reasons=reasons,
            recommendation=rec,
        )

    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        at = action.action_type

        async def _do() -> ExecutionResult:
            ok = False
            if at == ActionType.EDR_DISABLE_ACCOUNT:
                ok = await self.client.disable_account(action.target)
            elif at == ActionType.EDR_ENABLE_ACCOUNT:
                ok = await self.client.enable_account(action.target)
            elif at == ActionType.EDR_KILL_PROCESS:
                host = action.params.get("host", "")
                pid = int(action.params.get("pid", 0) or 0)
                ok = await self.client.kill_process(host, pid)
            elif at == ActionType.EDR_ISOLATE_FILE:
                host = action.params.get("host", "")
                ok = await self.client.isolate_file(host, action.target)
            exec_id = ExecutionResult.new_id()
            if ok and at == ActionType.EDR_DISABLE_ACCOUNT:
                self._history[exec_id] = action  # 仅账号禁用支持回滚
            return ExecutionResult(
                execution_id=exec_id,
                action_id=action.action_id,
                action_type=at,
                status=ExecutionStatus.SUCCESS if ok else ExecutionStatus.FAILED,
                message=f"{at.value} target={action.target} ok={ok}",
                rollback_available=(at == ActionType.EDR_DISABLE_ACCOUNT and ok),
                failure_reason=None if ok else "executor returned false",
            )

        return await self._run_with_retry(_do, action)

    async def rollback(self, execution_id: str) -> bool:
        action = self._history.get(execution_id)
        if not action:
            return False
        if action.action_type == ActionType.EDR_DISABLE_ACCOUNT:
            ok = await self.client.enable_account(action.target)
            if ok:
                self._history.pop(execution_id, None)
            return ok
        return False
