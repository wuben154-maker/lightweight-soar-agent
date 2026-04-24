"""白名单规则。

【降噪Agent·降噪与事件关联】

支持 IP/域名/进程工具签名 /主机名关键字等多种命中方式。命中后立即终止
流水线并标记为 suppressed。
"""

from __future__ import annotations

import ipaddress
from typing import Any, Iterable

from app.denoise._tmp_schemas import NormalizedAlert
from app.denoise.rules.base import BaseRule, RuleContext, RuleOutcome


def _ip_in_any(ip: str, networks: Iterable[str]) -> bool:
    """判断 IP 是否落在任何一个 CIDR/单 IP 集合中。"""
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for net in networks:
        try:
            if "/" in net:
                if addr in ipaddress.ip_network(net, strict=False):
                    return True
            else:
                if addr == ipaddress.ip_address(net):
                    return True
        except ValueError:
            continue
    return False


class WhitelistRule(BaseRule):
    """白名单规则。

    params 支持的字段（任意组合，均为可选）::

        scanner_ips: list[str]          # 内部扫描器 IP/CIDR
        health_check_domains: list[str] # 健康检查域名
        benign_tools: list[str]         # 良性工具进程名
        hostname_keywords: list[str]    # 主机名关键字（大小写不敏感）
        threat_intel_safe: list[str]    # 公开威胁情报白名单 IP
        safe_rule_names: list[str]      # 已知安全的命中规则名
    """

    rule_type = "whitelist"

    def apply(self, alert: NormalizedAlert, ctx: RuleContext) -> RuleOutcome:
        p: dict[str, Any] = self.params

        if _ip_in_any(alert.src_ip, p.get("scanner_ips", [])):
            return RuleOutcome(
                hits=[self.make_hit(f"源 IP {alert.src_ip} 命中内部扫描器白名单")],
                suppress=True,
            )

        if _ip_in_any(alert.src_ip, p.get("threat_intel_safe", [])):
            return RuleOutcome(
                hits=[self.make_hit(f"源 IP {alert.src_ip} 命中威胁情报白名单")],
                suppress=True,
            )

        domains = {d.lower() for d in p.get("health_check_domains", [])}
        if alert.dst_domain and alert.dst_domain.lower() in domains:
            return RuleOutcome(
                hits=[self.make_hit(f"目的域名 {alert.dst_domain} 为健康检查探测")],
                suppress=True,
            )

        tools = {t.lower() for t in p.get("benign_tools", [])}
        if alert.process_name and alert.process_name.lower() in tools:
            return RuleOutcome(
                hits=[self.make_hit(f"进程 {alert.process_name} 为已知良性工具")],
                suppress=True,
            )

        keywords = [k.lower() for k in p.get("hostname_keywords", [])]
        if alert.hostname:
            lower = alert.hostname.lower()
            for kw in keywords:
                if kw and kw in lower:
                    return RuleOutcome(
                        hits=[self.make_hit(f"主机名 {alert.hostname} 包含测试/沙箱关键字 '{kw}'")],
                        suppress=True,
                    )

        safe_rules = {r.lower() for r in p.get("safe_rule_names", [])}
        if alert.rule_name and alert.rule_name.lower() in safe_rules:
            return RuleOutcome(
                hits=[self.make_hit(f"命中规则 {alert.rule_name} 已登记为安全规则")],
                suppress=True,
            )

        return RuleOutcome()
