"""测试辅助：合成项目、临时目录、断言辅助。"""

from __future__ import annotations

from pathlib import Path

from docxmgr.diagnostics import Collector, Severity
from docxmgr.project import load_project


def _run(args: list[str]) -> int:
    """直接调 CLI 的 main：输出交给 pytest 的 capsys 捕获（测试里要断言报告文字）。"""
    from docxmgr.cli import main

    return main(args)


def init_project(tmp: Path, *, title: str = "测试报告", language: str = "zh", **kw) -> Path:
    from docxmgr.commands.init import run as init_run

    class NS:
        directory = tmp
        id = kw.get("id")
        force = kw.get("force", False)
        quiet = True
        format = "text"
        debug = False

    NS.title = title
    NS.language = language
    init_run(NS())
    return tmp


def load(tmp: Path) -> tuple[Collector, object | None]:
    c = Collector()
    return c, load_project(tmp, c)


def ids(c: Collector, severity: Severity | None = None) -> list[str]:
    return sorted(d.rule_id for d in c.items if severity is None or d.severity == severity)
