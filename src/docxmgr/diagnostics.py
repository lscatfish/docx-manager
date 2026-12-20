"""诊断模型：lint / verify / build 共用（ADR 006）。

一条诊断 = 规则 ID + 级别 + 实际 + 期望 + 建议 + 位置 + 来源层。
输出格式：text（默认）、json、github。
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARN = "warn"
    INFO = "info"


@dataclass(frozen=True, order=True)
class Location:
    """位置：源码用 file:line:col；产物用 part+xpath；渲染用 page。"""

    file: str | None = None
    line: int | None = None
    col: int | None = None
    end_line: int | None = None
    end_col: int | None = None
    part: str | None = None  # docx 部件名，如 word/document.xml
    xpath: str | None = None
    page: int | None = None

    def __str__(self) -> str:
        if self.page is not None:
            return f"pdf:page{self.page}"
        if self.part is not None:
            return f"docx:{self.part}" + (f"#{self.xpath}" if self.xpath else "")
        if self.file is not None:
            s = self.file
            if self.line is not None:
                s += f":{self.line}"
                if self.col is not None:
                    s += f":{self.col}"
            return s
        return "<no location>"


@dataclass
class Diagnostic:
    rule_id: str
    severity: Severity
    message: str
    expected: str | None = None
    suggestion: str | None = None
    location: Location | None = None
    context: str | None = None
    fixable: bool = False
    origin: str | None = None  # core | profile:<file>:<line> | project:<file>:<line>

    def to_dict(self) -> dict:
        d = asdict(self)
        d["severity"] = self.severity.value
        return d

    def format_text(self) -> str:
        loc = str(self.location) if self.location else "-"
        parts = [f"{loc} [{self.severity.value}] {self.rule_id}: {self.message}"]
        if self.expected:
            parts.append(f"（期望：{self.expected}")
            parts.append("；" if self.suggestion else "）")
        if self.suggestion:
            if not self.expected:
                parts.append("（")
            parts.append(f"建议：{self.suggestion}）")
        if self.context:
            ctx = self.context if len(self.context) <= 80 else self.context[:77] + "…"
            parts.append(f"  ⟪{ctx}⟫")
        return "".join(parts)


@dataclass
class Collector:
    """收集诊断；按（位置、规则）稳定排序，便于金样比对。"""

    items: list[Diagnostic] = field(default_factory=list)

    def add(self, d: Diagnostic) -> None:
        self.items.append(d)

    def extend(self, ds: Iterable[Diagnostic]) -> None:
        self.items.extend(ds)

    @property
    def has_error(self) -> bool:
        return any(d.severity == Severity.ERROR for d in self.items)

    @property
    def has_warn(self) -> bool:
        return any(d.severity == Severity.WARN for d in self.items)

    def count(self, severity: Severity) -> int:
        return sum(1 for d in self.items if d.severity == severity)

    def sorted(self) -> list[Diagnostic]:
        def key(d: Diagnostic):
            loc = d.location or Location()
            # 先按验收级别排：source（file）→ docx（part）→ pdf（page）→ 无位置。
            # 以前把 part 和 page 当两个独立维度，PDF 级的 part 为空字符串排最前，
            # 结果 pdf:page1 跑到 docx:… 前面——与三级验收的顺序相反。
            level = 0 if loc.file else 1 if loc.part else 2 if loc.page is not None else 3
            return (
                level,
                loc.file or "",
                loc.part or "",
                loc.line if loc.line is not None else -1,
                loc.col if loc.col is not None else -1,
                loc.page if loc.page is not None else -1,
                loc.xpath or "",
                d.rule_id,
                d.message,
            )

        return sorted(self.items, key=key)

    def summary(self) -> str:
        return (
            f"{self.count(Severity.ERROR)} error, "
            f"{self.count(Severity.WARN)} warn, "
            f"{self.count(Severity.INFO)} info"
        )


def format_json(collector: Collector, *, command: str, extra: dict | None = None) -> str:
    payload = {
        "schema_version": 1,
        "command": command,
        "summary": {
            "error": collector.count(Severity.ERROR),
            "warn": collector.count(Severity.WARN),
            "info": collector.count(Severity.INFO),
        },
        "diagnostics": [d.to_dict() for d in collector.sorted()],
    }
    if extra:
        payload.update(extra)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def format_github(collector: Collector) -> str:
    lines = []
    for d in collector.sorted():
        loc = d.location or Location()
        if loc.file and loc.line:
            lines.append(
                f"::{d.severity.value} file={loc.file},line={loc.line}"
                f"{',col=' + str(loc.col) if loc.col else ''}"
                f"::title={d.rule_id}::{d.message}"
            )
        else:
            lines.append(f"::{d.severity.value}::[{d.rule_id}] {loc or '-'!s} {d.message}")
    return "\n".join(lines)


def emit(
    collector: Collector, *, fmt: str, command: str, stream=None, extra: dict | None = None
) -> None:
    stream = stream or sys.stdout
    if fmt == "json":
        text = format_json(collector, command=command, extra=extra)
    elif fmt == "github":
        text = format_github(collector)
    else:
        rows = [d.format_text() for d in collector.sorted()]
        text = "\n".join(
            [*rows, "", f"摘要：{collector.summary()}"] if rows else [collector.summary()]
        )
    print(text, file=stream)
