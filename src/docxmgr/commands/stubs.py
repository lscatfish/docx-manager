"""占位命令（阶段 2+ 实现）：lint / build / verify / assets / review / versions。"""

from __future__ import annotations

import argparse

from ..commands import note
from ..exitcodes import OK


def _stub(
    name: str, help_: str, sub: argparse._SubParsersAction, *, project: bool = True, extra=None
) -> None:
    p = sub.add_parser(name, help=help_, description=f"{help_}（将在后续阶段实现）")
    if extra:
        extra(p)
    p.set_defaults(handler=run, needs_project=project, stub_name=name)


def _build_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--pdf", action="store_true", help="同时导出 PDF（需要 Word 或 LibreOffice 后端）"
    )
    p.add_argument("--backend", choices=("word", "libreoffice"), help="渲染后端")
    p.add_argument("-o", "--output", help="输出文件名（相对 build/）")


def register_lint(sub: argparse._SubParsersAction) -> None:
    _stub("lint", "源稿级检查（只报告，不改字）", sub)


def register_build(sub: argparse._SubParsersAction) -> None:
    _stub("build", "Markdown → DOCX（可选 PDF）", sub, extra=_build_opts)


def register_verify(sub: argparse._SubParsersAction) -> None:
    _stub("verify", "源稿 / DOCX / PDF 三级验收", sub)


def register_assets(sub: argparse._SubParsersAction) -> None:
    _stub("assets", "资源清单：list / check / deps", sub, project=True)


def register_review(sub: argparse._SubParsersAction) -> None:
    _stub("review", "审阅稿导出与来稿回收", sub)


def register_versions(sub: argparse._SubParsersAction) -> None:
    _stub("versions", "版本索引", sub)


def run(ns: argparse.Namespace) -> int:
    note(
        ns, f"docxmgr {ns.stub_name}：将在后续阶段实现；当前项目 {getattr(ns, 'project_dir', '-')}"
    )
    return OK
