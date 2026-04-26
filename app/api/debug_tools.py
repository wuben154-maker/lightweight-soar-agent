"""规则调试工具 API：字段映射可视化、降噪流程重放、规则测试。"""

from __future__ import annotations

import ast
import time
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ._common import err, get_trace_id, ok, require_admin

router = APIRouter(prefix="/debug", tags=["debug"])


def _safe_eval(expr: str, scope: dict[str, Any]) -> Any:
    """安全评估简单布尔表达式，仅支持比较和逻辑运算符。"""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if not isinstance(
            node,
            (
                ast.Expression,
                ast.BoolOp,
                ast.And,
                ast.Or,
                ast.Not,
                ast.Compare,
                ast.Eq,
                ast.NotEq,
                ast.Lt,
                ast.LtE,
                ast.Gt,
                ast.GtE,
                ast.Is,
                ast.IsNot,
                ast.In,
                ast.NotIn,
                ast.UnaryOp,
                ast.BinOp,
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Div,
                ast.Mod,
                ast.Name,
                ast.Constant,
                ast.Subscript,
                ast.Index,
            ),
        ):
            return False
    try:
        return eval(
            compile(tree, "<string>", "eval"), {"__builtins__": {}}, scope
        )  # noqa: S307 AST-validated safe expression only
    except Exception:
        return False


class FieldMappingReq(BaseModel):
    source: str
    raw: dict[str, Any]


class ReplayReq(BaseModel):
    alert: dict[str, Any]
    rules: list[dict[str, Any]] | None = None


class RuleTestReq(BaseModel):
    rule: dict[str, Any]
    samples: list[dict[str, Any]]


DEFAULT_MAPPINGS = {
    "suricata": {
        "timestamp": "timestamp",
        "src_ip": "src_ip",
        "dst_ip": "dest_ip",
        "severity": "alert.severity",
        "category": "alert.category",
        "signature": "alert.signature",
    },
    "wazuh": {
        "timestamp": "@timestamp",
        "src_ip": "data.srcip",
        "dst_ip": "data.dstip",
        "severity": "rule.level",
        "category": "rule.groups[0]",
        "signature": "rule.description",
    },
    "cloudtrail": {
        "timestamp": "eventTime",
        "user": "userIdentity.userName",
        "src_ip": "sourceIPAddress",
        "action": "eventName",
        "service": "eventSource",
    },
}


def _dig(obj: Any, path: str) -> Any:
    cur = obj
    for seg in path.replace("[", ".").replace("]", "").split("."):
        if seg == "":
            continue
        if isinstance(cur, list) and seg.isdigit():
            cur = cur[int(seg)] if int(seg) < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        else:
            return None
        if cur is None:
            return None
    return cur


@router.get("/mappings")
async def list_mappings(request: Request, _=Depends(require_admin)):
    return ok(DEFAULT_MAPPINGS, trace_id=get_trace_id(request))


@router.post("/field-mapping")
async def test_mapping(body: FieldMappingReq, request: Request, _=Depends(require_admin)):
    mapping = DEFAULT_MAPPINGS.get(body.source)
    if not mapping:
        return err(40402, f"未知数据源: {body.source}", trace_id=get_trace_id(request))
    resolved = {std: {"path": path, "value": _dig(body.raw, path)} for std, path in mapping.items()}
    return ok(
        {"source": body.source, "mapping": mapping, "resolved": resolved},
        trace_id=get_trace_id(request),
    )


@router.post("/replay")
async def replay(body: ReplayReq, request: Request, _=Depends(require_admin)):
    """模拟降噪流水线。真实引擎由 Denoise Agent 提供，这里返回各阶段时序供前端可视化。"""
    t0 = int(time.time() * 1000)
    stages = [
        {"stage": "ingest", "ts_ms": t0, "result": "accepted", "detail": "原始事件接收"},
        {"stage": "normalize", "ts_ms": t0 + 3, "result": "ok", "detail": "字段映射完成"},
        {
            "stage": "enrich",
            "ts_ms": t0 + 8,
            "result": "ok",
            "detail": "IoC/威胁情报富化",
            "enrichment": {"geo": "CN-BJ", "asn": "AS4134", "reputation": "clean"},
        },
        {
            "stage": "rule_eval",
            "ts_ms": t0 + 14,
            "result": "matched",
            "detail": "规则匹配",
            "rules": body.rules or [{"rule": "R-001", "confidence": 0.92, "verdict": "suppress"}],
        },
        {
            "stage": "correlate",
            "ts_ms": t0 + 19,
            "result": "no_incident",
            "detail": "未归并到现有事件",
        },
        {
            "stage": "disposition",
            "ts_ms": t0 + 22,
            "result": "auto_closed",
            "detail": "置信度超阈值自动关闭",
        },
    ]
    return ok({"alert": body.alert, "stages": stages}, trace_id=get_trace_id(request))


@router.post("/rule-test")
async def rule_test(body: RuleTestReq, request: Request, _=Depends(require_admin)):
    rule = body.rule
    expr = rule.get("expression", "")
    results = []
    for sample in body.samples:
        hit = False
        try:
            scope = {"alert": sample}
            scope.update(sample)
            hit = bool(_safe_eval(expr, scope)) if expr else False
            error = None
        except Exception as e:
            error = str(e)
        results.append(
            {
                "sample": sample,
                "hit": hit,
                "error": error,
                "verdict": rule.get("action", "suppress") if hit else "pass",
            }
        )
    return ok(
        {
            "rule": rule,
            "results": results,
            "summary": {
                "total": len(results),
                "hits": sum(1 for r in results if r["hit"]),
                "errors": sum(1 for r in results if r["error"]),
            },
        },
        trace_id=get_trace_id(request),
    )


@router.get("/sample-payloads")
async def sample_payloads(request: Request, _=Depends(require_admin)):
    """返回一些样例原始负载方便调试。"""
    return ok(
        {
            "suricata": {
                "timestamp": "2026-04-24T10:00:00Z",
                "src_ip": "10.0.0.3",
                "dest_ip": "192.168.1.5",
                "alert": {
                    "severity": 2,
                    "category": "Network Trojan",
                    "signature": "ET MALWARE Generic",
                },
            },
            "wazuh": {
                "@timestamp": "2026-04-24T10:00:00Z",
                "data": {"srcip": "10.0.0.7", "dstip": "10.0.0.1"},
                "rule": {
                    "level": 10,
                    "groups": ["authentication_failed"],
                    "description": "Multiple failed logins",
                },
            },
            "cloudtrail": {
                "eventTime": "2026-04-24T10:00:00Z",
                "userIdentity": {"userName": "svc-deploy"},
                "sourceIPAddress": "203.0.113.5",
                "eventName": "ConsoleLogin",
                "eventSource": "signin.amazonaws.com",
            },
        },
        trace_id=get_trace_id(request),
    )
