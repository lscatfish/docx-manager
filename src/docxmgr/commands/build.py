"""docxmgr build：Markdown → DOCX（可选 PDF）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..commands import note, resolve_path
from ..diagnostics import Collector, Diagnostic, Location, emit
from ..exitcodes import CONFIG, DIAGNOSTICS, ENVIRONMENT, INTERNAL, OK, USAGE
from ..project import load_project
from ..render.backend import RenderBackendError
from ..render.document import BuildResult, build_project
from ..rules import get
from ..timing import format_stages, report


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("build", help="Markdown → build/<id>.docx（可选 PDF）")
    p.add_argument("--pdf", action="store_true", help="同时导出 PDF（需 Word 或 LibreOffice）")
    p.add_argument(
        "--backend",
        choices=("word", "libreoffice", "auto"),
        default="auto",
        help="PDF 渲染后端（默认 auto：Word 优先）",
    )
    p.add_argument(
        "-o", "--output", type=Path, help="输出 .docx 路径（默认 build/<project-id>.docx）"
    )
    p.add_argument("--strict", action="store_true", help="warn 也视为失败（退出 1）")
    p.add_argument(
        "--keep-going", action="store_true", help="有 error 时仍尝试写出产物（默认有 error 不写）"
    )
    p.set_defaults(handler=run, needs_project=True)


def run(ns: argparse.Namespace) -> int:
    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None:
        emit(c, fmt=ns.format, command="build")
        return CONFIG
    if c.has_error and not ns.keep_going:
        # 配置/清单错误：不渲染，避免写出半成品
        emit(c, fmt=ns.format, command="build")
        print(
            "错误：项目配置有 error，未构建（加 --keep-going 强制）", file=sys.stderr
        ) if ns.format == "text" else None
        return CONFIG

    out = resolve_path(ns, ns.output) or (
        ns.project_dir / "build" / f"{project.manifest.project_id}.docx"
    )
    pdf = out.with_suffix(".pdf") if ns.pdf else None
    try:
        result: BuildResult = build_project(
            project,
            out_docx=out,
            pdf=pdf,
            backend=ns.backend,
            collector=c,
            keep_going=ns.keep_going,
        )
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return ENVIRONMENT
    except RenderBackendError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return ENVIRONMENT

    # 用户明确要了 PDF 却没出（无渲染后端）：要求的产物未交付，按 ADR 006 退出 1 而非 0。
    # 原因要带出来：以前只说"PDF 未生成"，而后端给的原因（Word 没装 / COM 启动失败 / LibreOffice 不在）
    # 躺在 result.unverified 里只在成功分支才打印——全新环境里只装 wheel 跑 --pdf 时撞到，看不出为什么。
    pdf_missing = ns.pdf and result.pdf_path is None
    if pdf_missing:
        why = (
            "；".join(u for u in result.unverified if u.startswith("PDF 渲染"))
            or "渲染后端未给出原因"
        )
        c.add(pdf_failed_diagnostic(why))
    emit(
        c,
        fmt=ns.format,
        command="build",
        extra={
            "output": str(result.docx_path) if result.docx_path else None,
            "pdf": str(result.pdf_path) if result.pdf_path else None,
            "pages": result.pages,
            "unverified": result.unverified,
            "timings_ms": report(
                result.timings
            ),  # 解析/素材/生成/写出 五段 + total（验收在 verify 命令）
        },
    )
    failed = c.has_error or (ns.strict and c.has_warn) or pdf_missing
    if ns.format == "text":
        not_written = result.docx_path is None
        if failed:
            reason = "有诊断未通过" if (c.has_error or (ns.strict and c.has_warn)) else ""
            if pdf_missing:
                reason = (reason + "；" if reason else "") + "要求了 --pdf 但 PDF 未生成"
            # 没写出产物就别说"构建完成"（H9：上一次的有效产物保持不动）
            head = (
                "未构建：有 error，产物未写出（上一次的产物保持不动）——"
                if not_written
                else "构建完成，但"
            )
            print(f"{head}{reason}。", file=sys.stderr)
            for u in result.unverified:
                print(f"  原因：{u}", file=sys.stderr)
        else:
            note(
                ns,
                f"已生成 {result.docx_path}"
                + (f" 与 PDF（{result.backend}，{result.pages} 页）" if result.pdf_path else ""),
            )
            for u in result.unverified:
                note(ns, f"未验证：{u}")
        if getattr(ns, "debug", False):
            note(ns, f"耗时：{format_stages(result.timings)}")
    # 有 error 时退出 1；产物是否写出取决于 --keep-going（H9）
    return DIAGNOSTICS if failed else OK


def pdf_failed_diagnostic(reason: str) -> Diagnostic:
    """`--pdf` 要求了 PDF 却没出来的那条诊断。`build` 与 `verify --build --pdf` 共用：两个命令对
    "要了 PDF 而没出"必须是同一种说法、同一个级别（error → 退出 1）。"""
    return Diagnostic(
        "BUILD/PDF-FAILED",
        get("BUILD/PDF-FAILED").default,
        f"要求了 --pdf 但 PDF 未生成：{reason}",
        expected="安装 Word（Windows）或 LibreOffice 并在 PATH 里；或 --backend 指定",
        location=Location(part="<environment>"),
    )


def _unused(*_):  # pragma: no cover
    return USAGE, INTERNAL
