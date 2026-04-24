"""攻击链模式库。

【降噪Agent·降噪与事件关联】

至少 5 种典型攻击链模式。每个模式用有序的攻击阶段序列表达，匹配时采用
"按序包含"（subsequence）的宽松匹配——只要告警序列中出现所有阶段且顺序
与模式一致即视为匹配，允许中间存在其他阶段。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.incident.schemas import AttackStage


@dataclass(frozen=True)
class AttackPattern:
    """攻击链模式定义。"""

    pattern_id: str
    name: str
    stages: tuple[AttackStage, ...]
    description: str
    base_confidence: float = 0.8


ATTACK_PATTERNS: list[AttackPattern] = [
    AttackPattern(
        pattern_id="AP001",
        name="扫描-利用-提权-横移-外传",
        stages=(
            AttackStage.RECON,
            AttackStage.EXPLOIT,
            AttackStage.PRIV_ESC,
            AttackStage.LATERAL,
            AttackStage.EXFIL,
        ),
        description="完整 APT Kill Chain，全阶段告警出现则高置信度事件",
        base_confidence=0.95,
    ),
    AttackPattern(
        pattern_id="AP002",
        name="扫描-利用-提权",
        stages=(
            AttackStage.RECON,
            AttackStage.EXPLOIT,
            AttackStage.PRIV_ESC,
        ),
        description="初始入侵 + 获取管理员权限，常见早期入侵链",
        base_confidence=0.85,
    ),
    AttackPattern(
        pattern_id="AP003",
        name="利用-横移-外传",
        stages=(
            AttackStage.EXPLOIT,
            AttackStage.LATERAL,
            AttackStage.EXFIL,
        ),
        description="跳过显式扫描，直接利用已知漏洞内网横移并窃取数据",
        base_confidence=0.88,
    ),
    AttackPattern(
        pattern_id="AP004",
        name="提权-横移",
        stages=(
            AttackStage.PRIV_ESC,
            AttackStage.LATERAL,
        ),
        description="已有立足点的横向扩张",
        base_confidence=0.75,
    ),
    AttackPattern(
        pattern_id="AP005",
        name="扫描-外传",
        stages=(
            AttackStage.RECON,
            AttackStage.EXFIL,
        ),
        description="异常外连+敏感数据外传，疑似 C2 回连",
        base_confidence=0.7,
    ),
]


def _normalize_stage(raw: str) -> AttackStage | None:
    """把字符串映射到 AttackStage 枚举，未知返回 None。"""
    if not raw:
        return None
    raw = raw.lower()
    mapping = {
        "recon": AttackStage.RECON,
        "reconnaissance": AttackStage.RECON,
        "侦察": AttackStage.RECON,
        "scan": AttackStage.RECON,
        "exploit": AttackStage.EXPLOIT,
        "exploitation": AttackStage.EXPLOIT,
        "利用": AttackStage.EXPLOIT,
        "privilege_escalation": AttackStage.PRIV_ESC,
        "priv_esc": AttackStage.PRIV_ESC,
        "提权": AttackStage.PRIV_ESC,
        "lateral_movement": AttackStage.LATERAL,
        "lateral": AttackStage.LATERAL,
        "横移": AttackStage.LATERAL,
        "exfiltration": AttackStage.EXFIL,
        "exfil": AttackStage.EXFIL,
        "外传": AttackStage.EXFIL,
    }
    return mapping.get(raw)


def _is_subsequence(pattern: tuple[AttackStage, ...], seq: list[AttackStage]) -> bool:
    """判断 pattern 是否为 seq 的有序子序列。"""
    it = iter(seq)
    return all(stage in it for stage in pattern)


def match_patterns(stages_in_order: list[str]) -> list[tuple[AttackPattern, float]]:
    """对一段按时间排序的攻击阶段序列匹配所有已知模式。

    返回 (模式, 置信度) 列表。置信度 = 模式基础置信度 × (匹配阶段数/模式阶段数)。
    """
    normalized: list[AttackStage] = []
    for s in stages_in_order:
        stage = _normalize_stage(s)
        if stage is not None:
            normalized.append(stage)

    matches: list[tuple[AttackPattern, float]] = []
    for pattern in ATTACK_PATTERNS:
        if _is_subsequence(pattern.stages, normalized):
            score = pattern.base_confidence
            matches.append((pattern, score))
    matches.sort(key=lambda x: x[1], reverse=True)
    return matches
