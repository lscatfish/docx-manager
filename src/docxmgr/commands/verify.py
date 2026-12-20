"""docxmgr verify：三级验收（ADR 005）。source（lint）/ docx（OOXML）/ pdf（已知后端）。

只读；三个级别分开报告、不互相替代；报告始终有"未验证项"一栏。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..commands import note
from ..diagnostics import Collector, Diagnostic, Location, Severity, emit
from ..exitcodes import CONFIG, DIAGNOSTICS, OK
from ..lint import run_lint
from ..md.parser import parse_markdown
from ..project import load_project

LEVELS = ("source", "docx", "pdf")


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("verify", help="三级验收：source / docx / pdf（分开报告，列出未验证项）")
    p.add_argument(
        "--levels",
        default="source,docx",
        help="要跑的级别，逗号分隔（默认 source,docx；pdf 需已有 PDF 或加 --build --pdf）",
    )
    p.add_argument("--build", action="store_true", help="先构建再验收（等同先跑 build）")
    p.add_argument("--pdf", action="store_true", help="与 --build 搭配：同时导出 PDF 并跑 pdf 级")
    p.add_argument(
        "--backend",
        choices=("word", "libreoffice", "auto"),
        default="auto",
        help="PDF 渲染后端（默认 auto）",
    )
    p.add_argument("--docx", type=Path, help="验收指定 .docx（默认 build/<id>.docx）")
    p.add_argument("--pdf-file", type=Path, help="验收指定 PDF（默认 build/<id>.pdf）")
    p.add_argument(
        "--require",
        action="append",
        default=[],
        metavar="LEVEL[:BACKEND]",
        help="要求某级别必须被验证过，否则非零；可带后端名，如 pdf:word（可重复）",
    )
    p.add_argument("--strict", action="store_true", help="warn 也视为失败（退出 1）")
    p.set_defaults(handler=run, needs_project=True)


def run(ns: argparse.Namespace) -> int:
    from ..verify import verify_docx, verify_pdf

    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None:
        emit(c, fmt=ns.format, command="verify")
        return CONFIG

    levels = [x.strip() for x in ns.levels.split(",") if x.strip()]
    bad = [x for x in levels if x not in LEVELS]
    if bad:
        print(f"错误：未知级别 {bad}；可选 {list(LEVELS)}", file=sys.stderr)
        return CONFIG
    unverified: list[str] = []
    ran: list[str] = []
    backend: str | None = None
    pages: int | None = None

    # ---- 可选：先构建 ----
    docx_path = ns.docx or (ns.project_dir / "build" / f"{project.manifest.project_id}.docx")
    pdf_path = ns.pdf_file or docx_path.with_suffix(".pdf")
    if ns.build:
        from ..render.backend import RenderBackendError
        from ..render.document import build_project

        try:
            result = build_project(
                project,
                out_docx=docx_path,
                pdf=(pdf_path if ns.pdf else None),
                backend=ns.backend,
                collector=c,
            )
            docx_path = result.docx_path
            backend = result.backend
            pages = result.pages
            if result.pdf_path:
                pdf_path = result.pdf_path
        except RenderBackendError as exc:
            unverified.append(f"PDF 渲染（{exc}）")
        if ns.pdf and backend is None:
            unverified.append("PDF 渲染（无可用后端）")

    # ---- source ----
    docs: list[tuple[object, object]] = []
    if "source" in levels:
        ran.append("source")
        for part in project.manifest.parts:
            if part.source:
                src = (project.root / part.source).resolve()
                if src.is_file():
                    docs.append(
                        (part, parse_markdown(src.read_bytes().decode("utf-8"), file=part.source))
                    )
        run_lint(project, c, parts=docs)
    else:
        unverified.append("source 级（未要求）")

    # ---- docx ----
    if "docx" in levels:
        if docx_path.is_file():
            ran.append("docx")
            if not docs:
                for part in project.manifest.parts:
                    if part.source:
                        src = (project.root / part.source).resolve()
                        if src.is_file():
                            docs.append(
                                (
                                    part,
                                    parse_markdown(
                                        src.read_bytes().decode("utf-8"), file=part.source
                                    ),
                                )
                            )
            verify_docx(docx_path, project, docs, c)
        else:
            unverified.append(f"docx 级（{docx_path.name} 不存在；加 --build）")
    else:
        unverified.append("docx 级（未要求）")

    # ---- pdf ----
    if "pdf" in levels:
        if backend is None:
            # 没有本次构建的后端记录：只能从 build.json 或 --backend 参数推断
            bj = docx_path.with_suffix(".build.json")
            if bj.is_file():
                import json

                try:
                    backend = json.loads(bj.read_text(encoding="utf-8")).get("backend")
                except Exception:
                    backend = None
            elif ns.backend != "auto":
                backend = ns.backend
        if pdf_path.is_file() and backend:
            ran.append("pdf")
            try:
                info = verify_pdf(pdf_path, project, c, backend=backend)
                pages = pages or info["pages"]
            except ImportError:
                unverified.append("pdf 级（缺 pypdfium2：uv sync --extra pdf）")
        elif pdf_path.is_file():
            unverified.append(
                "pdf 级（有 PDF 但未知渲染后端——按 ADR 005 不能把未知来源的 PDF 当验收证据）"
            )
        else:
            unverified.append("pdf 级（无 PDF；加 --build --pdf）")
    else:
        unverified.append("pdf 级（未要求）")

    if "PDF/NOT-VERIFIED" in project.rules and "pdf" not in ran:
        eff = project.rules["PDF/NOT-VERIFIED"]
        lv = getattr(eff.level, "value", eff.level)
        if lv not in ("off",) and lv != "off":
            c.add(
                Diagnostic(
                    "PDF/NOT-VERIFIED",
                    Severity(lv),
                    "PDF 级检查未执行",
                    expected="有渲染后端或显式 --levels pdf",
                    location=Location(part="word/document.xml") if docx_path.is_file() else None,
                )
            )

    extra = {
        "levels_run": ran,
        "unverified": unverified,
        "backend": backend,
        "pages": pages,
        "docx": str(docx_path) if docx_path.is_file() else None,
        "pdf": str(pdf_path) if pdf_path.is_file() else None,
    }
    emit(c, fmt=ns.format, command="verify", extra=extra)
    if ns.format == "text":
        note(
            ns,
            f"已验证级别：{', '.join(ran) or '（无）'}"
            + (f"（后端 {backend}，{pages} 页）" if backend else ""),
        )
        if unverified:
            note(ns, "未验证项：")
            for u in unverified:
                note(ns, f"  - {u}")

    failed = c.has_error or (ns.strict and c.has_warn)
    # --require LEVEL[:BACKEND]
    for req in ns.require:
        lvl, _, be = req.partition(":")
        if lvl not in LEVELS:
            print(f"错误：--require 的级别 {lvl!r} 未知", file=sys.stderr)
            return CONFIG
        if lvl not in ran:
            failed = True
            print(
                f"错误：要求验证 {lvl} 级，但未执行：{[u for u in unverified if lvl in u] or unverified}",
                file=sys.stderr,
            )
        elif be and (backend or "").split("-")[0] != be:
            failed = True
            print(f"错误：要求 {lvl} 级由 {be} 验证，实际后端 {backend}", file=sys.stderr)
    return DIAGNOSTICS if failed else OK
