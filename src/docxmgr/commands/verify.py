"""docxmgr verify：三级验收（ADR 005）。source（lint）/ docx（OOXML）/ pdf（已知后端）。

只读；三个级别分开报告、不互相替代；报告始终有"未验证项"一栏。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..commands import note, resolve_path
from ..diagnostics import Collector, Diagnostic, Location, Severity, emit
from ..exitcodes import CONFIG, DIAGNOSTICS, OK
from ..lint import run_lint
from ..md.parser import parse_markdown
from ..project import load_project
from ..timing import format_stages, merge_timings, new_timings, report, timed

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


def _sha256(path: Path) -> str | None:
    """文件的 sha256；不存在或读不了返回 None。"""
    import hashlib

    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _same_file(a: Path, b: Path) -> bool:
    """两个路径是否指向同一个文件（绝对化 + 规范化后比较；不依赖文件存在）。"""
    try:
        return a.resolve(strict=False) == b.resolve(strict=False)
    except OSError:
        return False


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
    # "本次构建是否真的产出了 PDF"。必须与 pdf_path.is_file() 分开：H9 保证渲染失败时上一次的
    # 有效产物原样留着，所以文件"存在"几乎永远为真。以前把存在当成了"本次生成"，于是旧的 Word PDF
    # 被当成本次产物验收，还按用户传的 --backend 标成 libreoffice（ADR 005：不得出现假的"已验"）。
    pdf_fresh: bool | None = None  # None = 没构建，不知道
    stale_layout = False  # 没构建时：PDF 仍是原份，但 DOCX 已重新生成（PDF 对应的是旧版面）
    timings = new_timings()  # verify 段在这里累加；--build 时再并入 build 的四段

    # ---- 可选：先构建 ----
    docx_path = resolve_path(ns, ns.docx) or (
        ns.project_dir / "build" / f"{project.manifest.project_id}.docx"
    )
    pdf_path = resolve_path(ns, ns.pdf_file) or docx_path.with_suffix(".pdf")
    build_target = docx_path  # 构建失败时 docx_path 会变成 None，先把目标路径留住
    build_failed = False
    if ns.build:
        from ..render.document import build_project

        # build_project 自己捕获 RenderBackendError（写进 result.unverified），不会往外抛——
        # 这里不需要 try/except。渲染失败的权威信号是 result.pdf_path is None。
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
        pdf_fresh = result.pdf_path is not None
        timings = merge_timings(result.timings, timings)
        if docx_path is None:
            # 本次构建有 error、产物未写出（H9）：build/ 里的旧 docx 不是这次的证据，不能拿去验
            # 旧产物然后说"docx 级通过"——那是验收工具撒谎。
            not_built = next(
                (u for u in result.unverified if u.startswith("构建产物")), "本次构建有 error"
            )
            unverified.append(f"docx 级（{not_built}）")
            if ns.pdf:
                unverified.append(f"pdf 级（{not_built}）")
            build_failed = True
            # 指到一个肯定不存在的路径：后面所有 is_file() 自然为假，各处走"没有产物"的分支，
            # 不会回退去验 build/ 里的旧文件（旧 PDF 同理）
            docx_path = build_target.with_name(build_target.name + ".not-built")
            pdf_path = docx_path.with_suffix(".pdf")
        if result.pdf_path:
            pdf_path = result.pdf_path
        if ns.pdf and not pdf_fresh:
            # 构建失败时原因已在"构建产物（…）"里说过，不再重复"PDF 渲染失败"
            # 带上具体原因（result.unverified 里有），不要只说"无可用后端"
            reason = next(
                (u for u in result.unverified if u.startswith("PDF 渲染")), "PDF 渲染失败"
            )
            if not build_failed:
                unverified.append(f"pdf 级（{reason}；build/ 里的旧 PDF 不作为本次验收证据）")
        unverified.extend(u for u in result.unverified if not u.startswith("PDF 渲染"))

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
        with timed(timings, "verify"):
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
            with timed(timings, "verify"):
                verify_docx(docx_path, project, docs, c)
        else:
            if not build_failed:  # 构建失败的原因上面已说过，不再说"加 --build"
                unverified.append(f"docx 级（{docx_path.name} 不存在；加 --build）")
    else:
        unverified.append("docx 级（未要求）")

    # ---- pdf ----
    # 只有"本次构建真的产出了 PDF"，或"没构建、但 build.json 记录了后端"才验。
    # 用户传的 --backend 是**意图**不是**事实**：它证明不了 build/ 里那份 PDF 是谁渲染的。
    # 以前 ns.backend != "auto" 就直接拿来当声明，于是一次失败的渲染配上旧 PDF 能冒充成功。
    if "pdf" in levels and pdf_fresh is False:
        # 渲染失败：上面已记带原因的未验证项；build/ 里的旧 PDF 不作为证据，不碰
        pass
    elif "pdf" in levels:
        if backend is None and pdf_fresh is None:
            # 没构建：只能从 build.json 推断（那是构建时写下的事实）；推断不出就按未知来源处理。
            # 两个指纹都要对上才采信：
            #   PDF  的 sha256 —— 文件被换过/手工生成过，记录就不再说明它的来源；
            #   DOCX 的 sha256 —— 改稿后只 build 不带 --pdf，PDF 还是原份，但对应的是**旧版面**。
            # 只核 PDF 不核 DOCX 时，一份 5 页的旧 PDF 能给已经变成 7 节的新稿"验收通过"。
            # 记录描述的是**这一份** PDF：先按 PDF 的位置找（<pdf>.build.json），再看 DOCX 旁边的。
            # 以前只按 docx_path 找——--docx 指到别处而 --pdf-file 指向有记录的 PDF 时，
            # 会被误报成"未知渲染后端"（偏保守，但不合理）。
            # 但候选记录必须**自认是这份 PDF**（记录里的 pdf 路径与眼前这份是同一个文件）：
            # 否则把 PDF 复制到别处，它能借默认位置那份记录的 pdf_sha256（内容相同）通过验收。
            candidates = [pdf_path.with_suffix(".build.json"), docx_path.with_suffix(".build.json")]
            for bj in candidates:
                if not bj.is_file():
                    continue
                import json

                try:
                    rec = json.loads(bj.read_text(encoding="utf-8"))
                    rec_pdf = Path(rec["pdf"]) if rec.get("pdf") else None
                    if rec_pdf is not None and not _same_file(rec_pdf, pdf_path):
                        continue  # 这份记录说的是别的 PDF
                    digest = _sha256(pdf_path)
                    if rec.get("backend") and digest and rec.get("pdf_sha256") == digest:
                        # 版面新旧要拿记录里那份 DOCX 比（不是用户 --docx 指的那份）
                        rec_docx = Path(rec["docx"]) if rec.get("docx") else docx_path
                        cur = _sha256(rec_docx) or _sha256(docx_path)
                        if rec.get("docx_sha256") and cur and rec["docx_sha256"] != cur:
                            stale_layout = True
                        else:
                            backend = rec["backend"]
                        break
                except Exception:
                    backend = None
        if pdf_path.is_file() and backend:
            # 先做检查、成功了才记 ran：以前先 ran.append 再调 verify_pdf，导入失败时
            # "pdf" 已经留在 ran 里——报告既写"已验证 pdf"又写"未验证：缺 pypdfium2"，
            # --require pdf 与 --strict 都被 "pdf" in ran 骗过（子代理实跑抓到）。
            try:
                with timed(timings, "verify"):
                    info = verify_pdf(pdf_path, project, c, backend=backend)
            except ImportError:
                unverified.append(
                    "pdf 级（缺 pypdfium2：安装可选依赖 docx-manager[pdf]；仓库开发环境用 uv sync --extra pdf）"
                )
            else:
                ran.append("pdf")
                pages = pages or info["pages"]
        elif pdf_path.is_file() and stale_layout:
            unverified.append(
                "pdf 级（PDF 是上一次构建的版面：DOCX 已重新生成而 PDF 未更新——加 --build --pdf 重新导出）"
            )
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
        "timings_ms": report(timings),  # 解析/素材/生成/写出/验收 五段 + total
    }
    emit(c, fmt=ns.format, command="verify", extra=extra)
    if ns.format == "text":
        # 后缀只在 pdf 级真的验过时才写：以前 backend 非空就加，缺 pypdfium2 时会打印
        # "已验证级别：（无）（后端 word，None 页）"——什么都没验，却像验过了只是页数未知。
        note(
            ns,
            f"已验证级别：{', '.join(ran) or '（无）'}"
            + (f"（后端 {backend}，{pages} 页）" if backend and "pdf" in ran else ""),
        )
        if getattr(ns, "debug", False):
            note(ns, f"耗时：{format_stages(timings)}")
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
