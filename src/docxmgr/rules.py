"""规则注册表：每条规则的元数据住在代码里（唯一定义处），文档由它生成。

级别决议顺序：核心默认 ← profile ← 项目覆盖；结果不得低于 ``min_level``。
"off" 不是 Severity，而是配置值：表示关闭规则。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from .diagnostics import Severity

Level = Severity | Literal["off"]

_RANK: dict[str, int] = {"off": -1, "info": 0, "warn": 1, "error": 2}

CATEGORIES = ("TOOL", "TEMPLATE", "NATIONAL", "TEAM", "LEGACY")
LAYERS = ("core", "profile", "project")


def parse_level(value: object) -> Level:
    """把 TOML 里的字符串解析成级别；非法值抛 ValueError（调用方转 CFG 诊断）。"""
    if isinstance(value, Severity):
        return value
    if value == "off":
        return "off"
    if isinstance(value, str) and value in ("error", "warn", "info"):
        return Severity(value)
    raise ValueError(f"非法级别 {value!r}，应为 error/warn/info/off")


def rank(level: Level | str) -> int:
    """严重度序：off(-1) < info(0) < warn(1) < error(2)。请求级别 rank **小于** 最低允许 rank 即为降级。"""
    key = level.value if isinstance(level, Severity) else str(level)
    return _RANK[key]


@dataclass(frozen=True)
class RuleDef:
    rule_id: str  # AREA/NAME
    title: str
    description: str
    default: Severity
    min_level: Severity = Severity.INFO  # 不可被覆盖到低于此（INFO 表示可关）
    fixable: bool = False
    category: str = "TOOL"  # TOOL | TEMPLATE | NATIONAL | TEAM | LEGACY
    params: dict = field(default_factory=dict)  # 默认参数
    since: str = "0.1.0"
    layer: str = "core"  # core | profile | project（默认应在哪一层启用）
    can_disable: bool = True


REGISTRY: dict[str, RuleDef] = {}


def rule(
    rule_id: str,
    title: str,
    description: str,
    *,
    default: Severity = Severity.ERROR,
    min_level: Severity = Severity.INFO,
    fixable: bool = False,
    category: str = "TOOL",
    params: dict | None = None,
    layer: str = "core",
    can_disable: bool = True,
) -> None:
    """登记一条规则（模块导入期调用；重复登记即编程错误）。"""
    if rule_id in REGISTRY:
        raise ValueError(f"重复登记规则 {rule_id}")
    area, sep, name = rule_id.partition("/")
    if not sep or not area or not name or "/" in name:
        raise ValueError(f"规则 ID 须为 AREA/NAME：{rule_id}")
    if category not in CATEGORIES:
        raise ValueError(f"未知类别 {category}")
    if layer not in LAYERS:
        raise ValueError(f"未知层 {layer}")
    REGISTRY[rule_id] = RuleDef(
        rule_id,
        title,
        description,
        default,
        min_level,
        fixable,
        category,
        params or {},
        layer=layer,
        # min_level 高于 INFO 即为保护类规则：不可关闭
        can_disable=can_disable and min_level is Severity.INFO,
    )


def get(rule_id: str) -> RuleDef:
    try:
        return REGISTRY[rule_id]
    except KeyError:
        raise KeyError(f"未登记的规则 {rule_id}") from None


def known_ids() -> list[str]:
    return sorted(REGISTRY)


@dataclass(frozen=True)
class ResolvedLevel:
    level: Level
    origin: str  # core | profile:<file>:<line> | project:<file>:<line>
    rule: RuleDef


class LevelLocked(Exception):
    """请求的级别低于规则允许的最低级别。"""

    def __init__(self, rule_id: str, requested: Level, minimum: Severity):
        self.rule_id, self.requested, self.minimum = rule_id, requested, minimum
        super().__init__(
            f"{rule_id} 请求 {requested}，但该规则最低允许 {minimum.value}"
            "（保护类规则不可关闭或降级）"
        )


def resolve_level(
    rule_id: str,
    overrides: Iterable[tuple[Level, str]] = (),
) -> ResolvedLevel:
    """按 core ← profile ← project 顺序取最后一个合法覆盖，并校验不低于 min_level。"""
    rd = get(rule_id)
    level: Level = rd.default
    origin = "core"
    unrestricted = rd.min_level is Severity.INFO  # INFO = 任何级别均可，含关闭
    for requested, source in overrides:
        req = parse_level(requested)
        if not unrestricted and rank(req) < rank(rd.min_level):
            raise LevelLocked(rule_id, req, rd.min_level)
        level, origin = req, source
    return ResolvedLevel(level, origin, rd)
