"""TOML 读取与诊断转换。"""

from __future__ import annotations

import tomllib
from pathlib import Path

from ..diagnostics import Collector, Diagnostic, Location, Severity
from ..rules import get

HEX64 = set("0123456789abcdef")


def read_text(path: Path) -> str:
    # utf-8-sig：容忍 BOM（是否报告由调用方决定）
    return path.read_bytes().decode("utf-8-sig", errors="replace")


def load_toml(path: Path, collector: Collector, *, what: str) -> dict | None:
    """读取并解析 TOML；问题写入 collector，失败返回 None。"""
    if not path.is_file():
        collector.add(
            Diagnostic(
                "CFG/FILE-NOT-FOUND",
                Severity.ERROR,
                f"{what}文件不存在：{path}",
                expected="存在的 .toml 文件",
                location=Location(file=str(path)),
            )
        )
        return None
    text = read_text(path)
    try:
        data = tomllib.loads(text.lstrip("\ufeff"))
    except tomllib.TOMLDecodeError as exc:
        line = col = None
        msg = str(exc)
        # tomllib 的消息形如 "... (at line 3, column 5)" 或 "... (at line 3)"
        if "(at line " in msg:
            tail = msg.rsplit("(at line ", 1)[1].rstrip(")")
            parts = tail.split(",")
            try:
                line = int(parts[0].strip())
                col = int(parts[1].strip().removeprefix("column ")) if len(parts) > 1 else None
            except ValueError:
                pass
        collector.add(
            Diagnostic(
                "CFG/TOML-SYNTAX",
                Severity.ERROR,
                f"{what} TOML 语法错误：{msg}",
                location=Location(file=str(path), line=line, col=col),
            )
        )
        return None
    if not isinstance(data, dict):  # tomllib 顶层总是 dict；防御
        collector.add(
            Diagnostic(
                "CFG/SCHEMA", Severity.ERROR, f"{what}顶层应为表", location=Location(file=str(path))
            )
        )
        return None
    return data


def issue_diagnostics(
    issues, *, text: str, file: str, rule_id: str = "CFG/SCHEMA"
) -> list[Diagnostic]:
    """把 schema.Issue 列表转为 Diagnostic，尽力定位行号。"""
    from .schema import find_line

    out: list[Diagnostic] = []
    rd = get(rule_id)
    for it in issues:
        line = find_line(text, it)
        out.append(
            Diagnostic(
                rule_id,
                rd.default,
                f"{it.path or '<顶层>'}：{it.message}" if it.path else it.message,
                expected=it.expected,
                suggestion=None,
                location=Location(file=file, line=line),
                fixable=rd.fixable,
            )
        )
    return out


def is_sha256_hex(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in HEX64 for c in value.lower())
