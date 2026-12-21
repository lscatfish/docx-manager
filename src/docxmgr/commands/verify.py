"""docxmgr verify：三级验收（ADR 005）。source（lint）/ docx（OOXML）/ pdf（已知后端）。

只读；三个级别分开报告、不互相替代；报告始终有"未验证项"一栏。
"""

from __future__ import annotations

import argparse
import hashlib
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
REQUIRE_BACKENDS = ("word", "libreoffice")


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("verify", help="三级验收：source / docx / pdf（分开报告，列出未验证项）")
    p.add_argument(
        "--levels",
        default="source,docx",
        help="要跑的级别，逗号分隔（默认 source,docx；--build --pdf 会把 pdf 加进来）",
    )
    p.add_argument(
        "--build",
        action="store_true",
        help="先构建再验收（等同先跑 build：项目配置有 error 时不构建，退出 1）",
    )
    p.add_argument(
        "--pdf",
        action="store_true",
        help="与 --build 搭配：导出 PDF，并把 pdf 级加进要跑的级别（没出 PDF 则退出 1，同 build）",
    )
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
        help="要求某级别必须被验证过，否则非零；可带后端名（word / libreoffice），如 pdf:word（可重复）",
    )
    p.add_argument("--strict", action="store_true", help="warn 也视为失败（退出 1）")
    p.add_argument(
        "--keep-going",
        action="store_true",
        help="与 --build 搭配：项目配置有 error 时仍构建并验收（默认不构建）",
    )
    p.set_defaults(handler=run, needs_project=True)


def _sha256(path: Path) -> str | None:
    """文件的 sha256；不存在或读不了返回 None。"""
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


def _parse_requires(items: list[str]) -> list[tuple[str, str | None]] | str:
    """`LEVEL[:BACKEND]` → (级别, 后端)。有错返回一句错误文字（级别名拼错与 --levels 一样是退出 3）。"""
    out = []
    for req in items:
        lvl, _, be = req.partition(":")
        if lvl not in LEVELS:
            return f"--require 的级别 {lvl!r} 未知；可选 {list(LEVELS)}"
        if be and be not in REQUIRE_BACKENDS:
            return f"--require 的后端 {be!r} 未知；可选 {list(REQUIRE_BACKENDS)}（或不写后端）"
        out.append((lvl, be or None))
    return out


def _parse_sources(project) -> list[tuple[object, object]]:
    docs = []
    for part in project.manifest.parts:
        if part.source:
            src = (project.root / part.source).resolve()
            if src.is_file():
                docs.append(
                    (part, parse_markdown(src.read_bytes().decode("utf-8"), file=part.source))
                )
    return docs


def _backend_from_record(pdf_path: Path, docx_path: Path) -> tuple[str | None, bool]:
    """没构建时：从 build.json 推断这份 PDF 是谁渲染的（那是构建时写下的事实）。推断不出按未知来源处理。

    两个指纹都要对上才采信：
      PDF  的 sha256 —— 文件被换过/手工生成过，记录就不再说明它的来源；
      DOCX 的 sha256 —— 改稿后只 build 不带 --pdf，PDF 还是原份，但对应的是**旧版面**。
    只核 PDF 不核 DOCX 时，一份 5 页的旧 PDF 能给已经变成 7 节的新稿"验收通过"。
    记录描述的是**这一份** PDF：先按 PDF 的位置找（<pdf>.build.json），再看 DOCX 旁边的。
    以前只按 docx_path 找——--docx 指到别处而 --pdf-file 指向有记录的 PDF 时，
    会被误报成"未知渲染后端"（偏保守，但不合理）。
    但候选记录必须**自认是这份 PDF**（记录里的 pdf 路径与眼前这份是同一个文件）：
    否则把 PDF 复制到别处，它能借默认位置那份记录的 pdf_sha256（内容相同）通过验收。
    返回 (后端, 是否旧版面)。
    """
    for bj in (pdf_path.with_suffix(".build.json"), docx_path.with_suffix(".build.json")):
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
                    return None, True
                return rec["backend"], False
        except Exception:
            # 记录坏了 / 路径读不了：按未知来源处理
            return None, False
    return None, False


def _toc_note(backend: str | None) -> tuple[str, str]:
    """目录占位那条 info 的话与建议：PDF 里的目录刷新了没有，取决于导出它的后端（事实，不是 --backend）。"""
    from ..verify import (
        TOC_PDF_NOT_REFRESHED,
        TOC_PDF_REFRESHED,
        TOC_PDF_UNVERIFIED,
        TOC_REFRESHING_BACKENDS,
    )

    family = (backend or "").split("-")[0]
    if family in TOC_REFRESHING_BACKENDS:
        return TOC_PDF_REFRESHED, "交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF"
    if family == "libreoffice":
        return (
            TOC_PDF_NOT_REFRESHED,
            "交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；这种 PDF 只能当预览，"
            "交付件用 --backend word 导出",
        )
    return (
        TOC_PDF_UNVERIFIED,
        "交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；要交付 PDF，用 --build --pdf --backend word 导出并验收",
    )


def _body_margins_pt(docx_path: Path) -> tuple[float, float] | None:
    """产物的（上、下）页边距，磅，各节里最小的那个。版面级用它把页眉页脚排除在正文行之外；
    读不了返回 None（这时页眉页脚也当正文行）。"""
    try:
        import docx

        secs = docx.Document(str(docx_path)).sections
        return (
            min(float(s.top_margin.pt) for s in secs),
            min(float(s.bottom_margin.pt) for s in secs),
        )
    except Exception:
        # 没有 .docx 可读、或节属性残缺：不排除页眉页脚
        return None


def run(ns: argparse.Namespace) -> int:
    from ..commands.build import pdf_failed_diagnostic
    from ..verify import heading_texts, verify_docx, verify_pdf

    # ---- 参数先校验：--levels 与 --require 的级别名一视同仁，拼错就立刻退出，不跑任何检查 ----
    # 以前 --require 的级别名等全部检查跑完才校验：报告照常输出、最后才说参数错了。
    levels = [x.strip() for x in ns.levels.split(",") if x.strip()]
    bad = [x for x in levels if x not in LEVELS]
    if bad:
        print(f"错误：未知级别 {bad}；可选 {list(LEVELS)}", file=sys.stderr)
        return CONFIG
    requires = _parse_requires(ns.require)
    if isinstance(requires, str):
        print(f"错误：{requires}", file=sys.stderr)
        return CONFIG
    if ns.build and ns.pdf and "pdf" not in levels:
        levels.append(
            "pdf"
        )  # --pdf 的本意就是"导出 PDF 并验收它"：以前只出文件不验，与帮助文字不符

    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None:
        emit(c, fmt=ns.format, command="verify")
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
    render_failed = False  # 本次要了 PDF 而后端没出来
    timings = new_timings()  # verify 段在这里累加；--build 时再并入 build 的四段

    # ---- 可选：先构建 ----
    docx_path = resolve_path(ns, ns.docx) or (
        ns.project_dir / "build" / f"{project.manifest.project_id}.docx"
    )
    pdf_path = resolve_path(ns, ns.pdf_file) or docx_path.with_suffix(".pdf")
    build_target = docx_path  # 构建失败时 docx_path 会变成 None，先把目标路径留住
    not_built: str | None = None  # 本次没有可验收的新产物的原因（配置闸门 / 构建有 error）
    if ns.build:
        if c.has_error and not ns.keep_going:
            # 配置闸门：build 默认拒绝在配置有 error 时构建，verify --build 一样（H9：上一次的有效产物
            # 既不覆盖也不拿来充数）。以前照常把整份文档渲染一遍再由 build_project 丢掉——白费功夫，
            # 未验证项还把同一句话说两遍。
            not_built = "项目配置有 error，未构建；build/ 里的产物保持不动，也不作为本次验收证据"
        else:
            from ..render.document import build_project

            # build_project 自己捕获 RenderBackendError（写进 result.unverified），不会往外抛——
            # 这里不需要 try/except。渲染失败的权威信号是 result.pdf_path is None。
            result = build_project(
                project,
                out_docx=docx_path,
                pdf=(pdf_path if ns.pdf else None),
                backend=ns.backend,
                collector=c,
                keep_going=ns.keep_going,
            )
            docx_path = result.docx_path
            backend = result.backend
            pages = result.pages
            pdf_fresh = result.pdf_path is not None
            timings = merge_timings(result.timings, timings)
            render_failed = ns.pdf and not pdf_fresh
            if docx_path is None:
                # 本次构建有 error、产物未写出（H9）：build/ 里的旧 docx 不是这次的证据，不能拿去验
                # 旧产物然后说"docx 级通过"——那是验收工具撒谎。
                not_built = next(
                    (u for u in result.unverified if u.startswith("构建产物")),
                    "本次构建有 error，未写出",
                )
            if result.pdf_path:
                pdf_path = result.pdf_path
            if render_failed:
                # 与 build --pdf 同一条诊断（BUILD/PDF-FAILED，error → 退出 1）：以前 verify 只记一条
                # warn，要了 PDF 而没出却退出 0。原因要带出来，不要只说"无可用后端"。
                why = (
                    "本次构建有 error，DOCX 未写出，PDF 未导出"
                    if docx_path is None
                    else "；".join(u for u in result.unverified if u.startswith("PDF 渲染"))
                    or "渲染后端未给出原因"
                )
                c.add(pdf_failed_diagnostic(why))
                if docx_path is not None:
                    # build/ 里的旧 PDF 不作为本次验收证据，原样保留（H9）
                    unverified.append(f"pdf 级（{why}；build/ 里的旧 PDF 不作为本次验收证据）")
            # "构建产物（…）"已经并进各级的未验证项，不再单列一遍
            unverified.extend(
                u for u in result.unverified if not u.startswith(("PDF 渲染", "构建产物"))
            )
        if not_built is not None:
            unverified.append(f"docx 级（{not_built}）")
            # 指到一个肯定不存在的路径：后面所有 is_file() 自然为假，各处走"没有产物"的分支，
            # 不会回退去验 build/ 里的旧文件（旧 PDF 同理）
            docx_path = build_target.with_name(build_target.name + ".not-built")
            pdf_path = docx_path.with_suffix(".pdf")

    # ---- source ----
    docs: list[tuple[object, object]] = []
    if "source" in levels:
        ran.append("source")
        docs = _parse_sources(project)
        with timed(timings, "verify"):
            run_lint(project, c, parts=docs)
    else:
        unverified.append("source 级（未要求）")

    # ---- 没构建时：这份 PDF 是谁渲染的（目录占位的提示、pdf 级验不验都要用）----
    if pdf_fresh is None and not_built is None and pdf_path.is_file():
        backend, stale_layout = _backend_from_record(pdf_path, docx_path)

    # ---- docx ----
    headings: list[str] = []
    if "docx" in levels:
        if not_built is not None:
            pass  # 原因上面已说过，不再说"加 --build"
        elif docx_path.is_file():
            ran.append("docx")
            if not docs:
                docs = _parse_sources(project)
            pdf_note, toc_suggestion = _toc_note(backend)
            with timed(timings, "verify"):
                stats = verify_docx(
                    docx_path, project, docs, c, pdf_note=pdf_note, toc_suggestion=toc_suggestion
                )
            headings = list(stats["headings"])
        else:
            unverified.append(f"docx 级（{docx_path.name} 不存在；加 --build）")
    else:
        unverified.append("docx 级（未要求）")

    # ---- pdf ----
    # 只有"本次构建真的产出了 PDF"，或"没构建、但 build.json 记录了后端"才验。
    # 用户传的 --backend 是**意图**不是**事实**：它证明不了 build/ 里那份 PDF 是谁渲染的。
    if "pdf" not in levels:
        unverified.append("pdf 级（未要求）")
    elif not_built is not None:
        unverified.append(f"pdf 级（{not_built}）")
    elif render_failed:
        pass  # 渲染失败：上面已记带原因的未验证项；build/ 里的旧 PDF 不作为证据，不碰
    elif pdf_path.is_file() and backend:
        # 先做检查、成功了才记 ran：以前先 ran.append 再调 verify_pdf，导入失败时
        # "pdf" 已经留在 ran 里——报告既写"已验证 pdf"又写"未验证：缺 pypdfium2"，
        # --require pdf 与 --strict 都被 "pdf" in ran 骗过（子代理实跑抓到）。
        if not headings and docx_path.is_file():
            headings = heading_texts(docx_path, project)
        try:
            with timed(timings, "verify"):
                info = verify_pdf(
                    pdf_path,
                    project,
                    c,
                    backend=backend,
                    headings=headings,
                    body_margins_pt=_body_margins_pt(docx_path) if docx_path.is_file() else None,
                )
        except ImportError:
            unverified.append(
                "pdf 级（缺 pypdfium2：安装可选依赖 docx-manager[pdf]；仓库开发环境用 uv sync --extra pdf）"
            )
        else:
            ran.append("pdf")
            pages = pages or info["pages"]
            if info.get("fonts_unreadable"):
                unverified.append(
                    f"pdf 级字体回退检查（{info['fonts_unreadable']} 个文字对象读不到字体）"
                )
            if not info.get("fonts_judged"):
                unverified.append("pdf 级字体回退检查（模板里读不到字体，没有依据——不判）")
            if not docx_path.is_file():
                unverified.append("pdf 级孤标题检查（没有 .docx，取不到标题清单——不判）")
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
    for lvl, be in requires:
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
