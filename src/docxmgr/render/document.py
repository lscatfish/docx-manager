"""文档编排：项目 → DOCX。按 document.toml 的 [[parts]] 顺序装配，处理分节、封面、目录、页眉页脚、参考文献。"""

from __future__ import annotations

import copy
import dataclasses
import time
from dataclasses import dataclass, field
from pathlib import Path

import docx
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.shared import Length

from .. import rules_builtin  # noqa: F401
from ..assets import check_assets
from ..config.profile import Profile
from ..diagnostics import Collector, Diagnostic, Location, Severity
from ..md.model import Document, Equation, Heading, Math, iter_inlines, plain_text
from ..md.numbering import number_project
from ..md.parser import parse_markdown
from ..rules import get
from ..timing import new_timings, report
from .backend import RenderBackendError, docx_to_pdf
from .blocks import RenderContext, _add_par, render_blocks
from .citations import format_references_gbt7714
from .docx_writer import add_field, set_page_number_format
from .math import NO_XSL_MESSAGE, MathConverter, find_xsl


def _has_math(parsed: list[tuple[object, Document]]) -> bool:
    """各部件里是否有公式（行内 ``$…$`` 或独立 ``$$…$$``）。

    递归遍历解析结果里的 dataclass / list / tuple，不依赖模型的具体形状：列表项、表格单元格里的
    公式都算。Figure ↔ FigureGroup 互相引用，所以要防环。
    """
    seen: set[int] = set()

    def visit(obj) -> bool:
        if isinstance(obj, Math | Equation):
            return True
        if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
            if id(obj) in seen:
                return False
            seen.add(id(obj))
            return any(visit(getattr(obj, f.name)) for f in dataclasses.fields(obj))
        if isinstance(obj, list | tuple):
            return any(visit(x) for x in obj)
        return False

    return any(visit(doc) for _, doc in parsed)


@dataclass
class BuildResult:
    docx_path: Path | None
    pdf_path: Path | None = None
    pages: int | None = None
    backend: str | None = None
    parts_rendered: int = 0
    headings: list[tuple[int, str, str, str]] = field(
        default_factory=list
    )  # (level, label+title, bookmark, part_id)
    unresolved: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=new_timings)  # 五段耗时（ms），见 timing.py
    # 结构锚点：稳定 ID → docx 里的书签名（_Ref_<id>）。review export 用它生成审阅稿的锚点映射，
    # 来稿回收靠书签定位段落——不能靠媒体哈希或目录结构（WPS 往返会改写它们）。
    anchors: dict[str, str] = field(default_factory=dict)


def load_template_docx(path: Path) -> docx.document.Document:
    if not path.is_file():
        raise FileNotFoundError(f"基准模板不存在：{path}（docxmgr template build）")
    return docx.Document(str(path))


def _clear_body(document) -> None:
    """模板里只有样式与页面设置；清掉任何示例正文，保留 sectPr。"""
    body = document.element.body
    for child in list(body):
        if child.tag == qn("w:sectPr"):
            continue
        body.remove(child)


def build_project(
    project,
    *,
    out_docx: Path,
    pdf: Path | None = None,
    backend: str = "auto",
    collector: Collector | None = None,
    keep_going: bool = False,
) -> BuildResult:
    """Markdown → DOCX（可选 PDF）。

    H9：有 error 时不覆盖上一次的有效产物。写到临时文件，只有 collector 里没有 error
    （或调用方明确要求 ``keep_going``）才替换正式产物；否则临时文件删掉、``docx_path`` 留空。
    """
    collector = collector or Collector()
    manifest = project.manifest
    profile: Profile = project.profile
    root: Path = project.root
    result = BuildResult(docx_path=None)

    # ---- 1. 解析全部部件 + 编号 ----
    parsed: list[tuple[object, Document]] = []
    _t_parse = time.perf_counter()
    for part in manifest.parts:
        if part.source is None:
            continue
        src = (root / part.source).resolve()
        if not src.is_file():
            collector.add(
                Diagnostic(
                    "CFG/PART-SOURCE-MISSING",
                    get("CFG/PART-SOURCE-MISSING").default,
                    f"部件源文件不存在：{part.source}",
                    location=Location(file=str(manifest.path)),
                )
            )
            continue
        parsed.append((part, parse_markdown(src.read_text(encoding="utf-8"), file=part.source)))
    numbering = number_project(parsed, profile, collector)
    # 编号阶段产生的 XREF 诊断已入 collector
    # 属性诊断（ADR 009）：build 不跑 lint，但属性写错了不能静默进产物——与 lint 报同一批，有 error 就不写（H9）
    from ..lint import report_attr_diagnostics

    report_attr_diagnostics(project, parsed, collector)
    # 资产对账：build 不跑 lint，所以渲染前在这里做一遍——缺失/LFS 指针/哈希不符在这里报出来，
    # 渲染层 resolve_asset 只静默跳过拿不到本体的图（否则同一张图会报两条）。
    check_assets(project, parsed, collector)
    # 标记"本次进程已对账"：verify --build 会先 build 再 lint，两边共用同一个 project 对象，
    # lint 看到这个标记就不再对一遍（否则同一张图的诊断出现两次）。
    project._assets_checked = True
    result.timings["parse"] = (time.perf_counter() - _t_parse) * 1000.0
    _t_render = time.perf_counter()

    # ---- 2. 打开模板、清正文、建立上下文 ----
    document = load_template_docx(manifest.template_path)
    _clear_body(document)
    section = document.sections[0]
    page_w = Length(int(section.page_width) - int(section.left_margin) - int(section.right_margin))
    styles = profile.data.get("styles", {})
    layout = profile.data.get("layout", {})
    math = None
    if _has_math(parsed):
        # 只有文档里真有公式才去找 XSL：没有公式的文档在没装 Office 的机器上照样能构建
        # （以前每次 build 都先构造转换器，找不到 XSL 就整份构建失败）。
        # 找不到就把 math 留成 None：渲染层对每个公式各报一条带位置的 MATH/NO-BACKEND、按原文输出；
        # 这里再补一条环境级的，把"怎么修"说清楚（逐条诊断的建议栏是空的）。
        xsl = find_xsl()
        if xsl is not None:
            math = MathConverter(xsl)
        else:
            collector.add(
                Diagnostic(
                    "MATH/NO-BACKEND",
                    get("MATH/NO-BACKEND").default,
                    f"环境级：{NO_XSL_MESSAGE}（下面每个公式各报一条带位置的诊断，并按原文输出）",
                    location=Location(part="<environment>"),
                    suggestion=(
                        "在装有 Office 的机器上构建，或设置环境变量 DOCXMGR_MML2OMML_XSL "
                        "指向 MML2OMML.XSL"
                    ),
                )
            )

    ctx = RenderContext(
        doc=document,
        profile=profile,
        project_root=root,
        part_dir=root,
        assets=getattr(project, "assets", None),  # 没有资源清单时是 None：渲染层按默认处理
        path_base=getattr(project.manifest, "assets_path_base", "file"),
        assets_root=getattr(project.manifest, "assets_root", "assets"),
        numbering=numbering,
        collector=collector,
        math=math,
        xref_cfg=profile.data.get("xref", {}),
        styles=styles,
        layout=layout,
        page_width=page_w,
    )

    # ---- 3. 参考文献预编号：按首次引用顺序（顺序编码制）----
    bib_entries = _prepare_bibliography(project, parsed, profile, collector)
    ctx.cite_keys = {k: i + 1 for i, (k, _) in enumerate(bib_entries)}

    roles_cfg = profile.data.get("roles", {})
    first_content_section = True
    for part in manifest.parts:
        role_name = part.role
        role = roles_cfg.get(role_name, {})
        renderer = role.get("renderer", "markdown")
        if role.get("section") == "new" and not first_content_section:
            section = document.add_section(WD_SECTION.NEW_PAGE)
        first_content_section = False
        # 页码格式
        pn = role.get("page_numbering")
        if pn:
            fmt = {
                "decimal": "decimal",
                "upperRoman": "upperRoman",
                "lowerRoman": "lowerRoman",
                "none": "decimal",
            }[pn]
            set_page_number_format(section, fmt, start=1 if role.get("restart_numbering") else None)
        _header_footer(ctx, section, role, manifest, part, profile, _chapter_text(parsed, part))

        if renderer == "cover":
            _cover(ctx, manifest, profile, styles)
        elif renderer == "toc":
            _toc(ctx, profile, styles, role)
        elif renderer == "bibliography":
            _bibliography(ctx, profile, styles, bib_entries, role)
        elif renderer == "markdown":
            # 角色有固定标题（摘要/参考文献/心得体会…）且源稿不以 H1 开头时，插入角色标题
            if role.get("title") and not _has_h1(parsed, part):
                p = _add_par(ctx, "part.heading")
                p.add_run(role["title"])
            doc_i = next((i for i, (pp, _) in enumerate(parsed) if pp is part), None)
            if doc_i is not None:
                ctx.part_dir = (root / part.source).parent
                render_blocks(ctx, parsed[doc_i][1].blocks)
                _collect_headings(ctx, parsed[doc_i][1], part, result)
        else:
            collector.add(
                Diagnostic(
                    "CFG/UNKNOWN-RENDERER",
                    get("CFG/UNKNOWN-RENDERER").default,
                    f"未知渲染器 {renderer!r}",
                    location=Location(file=str(manifest.path)),
                )
            )
        result.parts_rendered += 1

    # 生成段含素材（图片读取/SVG 转换嵌在各部件渲染里）：report() 会把素材从生成里扣掉
    result.timings["render"] = (time.perf_counter() - _t_render) * 1000.0
    result.timings["assets"] = float(ctx.timings.get("assets", 0.0))
    _t_write = time.perf_counter()
    # ---- 5. 写出（先临时文件；没有 error 才替换——H9）----
    out_docx = Path(out_docx)
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_docx.with_suffix(".tmp.docx")
    document.save(str(tmp))
    if collector.has_error and not keep_going:
        # 资产 error（LFS 指针 / 缺失 / 损坏的图）是在渲染阶段攒下的，配置阶段的检查拦不住。
        # 以前这里无条件 replace：缺图的版本把上一次的有效产物覆盖掉了。
        tmp.unlink(missing_ok=True)
        result.docx_path = None
        result.unverified.append(
            f"构建产物（本次有 {collector.count(Severity.ERROR)} 个 error，未写出；"
            "上一次的产物保持不动——加 --keep-going 才强制写出）"
        )
        return result
    tmp.replace(out_docx)
    result.docx_path = out_docx

    if pdf is not None:
        try:
            result.backend = docx_to_pdf(out_docx, Path(pdf), backend=backend)
            result.pdf_path = Path(pdf)
            try:
                from .backend import pdf_page_count

                result.pages = pdf_page_count(Path(pdf))
            except Exception:
                result.unverified.append("PDF 页数")
        except RenderBackendError as exc:
            result.unverified.append(f"PDF 渲染（{exc}）")
    # write 段到"PDF 渲染完"为止。build.json 要记这个数，所以必须先结算再写记录——
    # 以前顺序反了（记录写在 try 体内、计时在它之后），JSON 里的 write 永远是 0.0。
    result.timings["write"] = (time.perf_counter() - _t_write) * 1000.0
    result.anchors = dict(ctx.bookmark_of)
    if result.pdf_path:
        _write_build_record(out_docx, Path(pdf), result)
    return result


def _write_build_record(docx: Path, pdf: Path, result: BuildResult) -> None:
    """把"这次是谁、渲染出了什么"写成事实记录（build.json），供之后不带 --build 的 verify 读取。

    以前 verify 声称"从 build.json 推断后端"，但从来没有谁写这个文件——实际是照抄用户传的 --backend。
    那是意图不是事实：产物由 LibreOffice 渲染、用户写 --backend word，报告就写 word。
    记录里带 PDF 的 sha256：verify 只在文件没被换过时才采信这份记录。
    写失败不影响构建产物（记录是附属品）；先写临时文件再替换，不留下半截 JSON。
    整个函数吞掉 OSError：读不到产物或写不了记录都只记一条未验证项，绝不让已经成功的构建失败。
    """
    import hashlib
    import json

    rec_path = docx.with_suffix(".build.json")
    tmp = rec_path.with_suffix(".tmp.build.json")
    try:
        rec = {
            "schema_version": 1,
            "backend": result.backend,
            "pages": result.pages,
            "docx": str(docx),
            "pdf": str(pdf),
            "docx_sha256": hashlib.sha256(docx.read_bytes()).hexdigest(),
            "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
            "timings_ms": report(result.timings),  # 解析/素材/生成/写出 五段 + total
        }
        tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(rec_path)
    except OSError:
        result.unverified.append("构建记录（build.json 未能写入）")
        tmp.unlink(missing_ok=True)


def _has_h1(parsed, part) -> bool:
    for pp, d in parsed:
        if pp is part:
            return any(isinstance(b, Heading) and b.level == 1 for b in d.blocks)
    return False


def _collect_headings(ctx: RenderContext, d: Document, part, result: BuildResult) -> None:
    for b in d.blocks:
        if isinstance(b, Heading) and b.level <= 3:
            title = plain_text(b.children)  # 行内片段里的文字也是标题文字
            label = (b.label or "") + title
            bm = ctx.bookmark(b.id) if b.id else ""
            result.headings.append((b.level, label, bm, part.id or part.role))


def _chapter_text(parsed, part) -> str:
    """部件里第一个一级标题的文字（不带编号）；没有就空串。页眉 {{chapter}} 用。"""
    for pp, d in parsed:
        if pp is not part:
            continue
        for b in d.blocks:
            if isinstance(b, Heading) and b.level == 1:
                return " ".join(plain_text(b.children).split())
    return ""


def _snapshot_master_header(ctx: RenderContext) -> None:
    """模板原始页眉的子元素快照——在第一次替换之前取。深拷贝要从它取，不能拿已被改过的第 0 节。
    状态放 ctx（不是模块全局）：同一进程 build 两个项目曾串用上一个项目的快照。"""
    if ctx.master_header is None:
        ctx.master_header = [copy.deepcopy(c) for c in ctx.doc.sections[0].header._element]


def _fill_header(section, children: list) -> None:
    """断链并写入给定内容（断链后 python-docx 挂的是空白页眉，不填就是空的）。"""
    section.header.is_linked_to_previous = False
    target = section.header._element
    for child in list(target):
        target.remove(child)
    for child in children:
        target.append(copy.deepcopy(child))


def _header_footer(
    ctx: RenderContext, section, role, manifest, part, profile, chapter: str = ""
) -> None:
    """页眉页脚按 Word 的链接语义处理。

    各节默认**共享**母版的页眉页脚（is_linked_to_previous=True）——页脚里的页码域也靠这个保留。
    给每节断链会各自挂一份空白页眉，页码全丢（真实项目试跑：7 节只剩第 0 节有页脚）。
    只在页眉有占位符且"替换结果和上一节不同"时才断链，断链后把模板原始页眉拷过来再替换。
    不拿部件 id 顶替：id 是给机器看的（5 章的页眉曾是目录那节的 "toc"）。
    {{part}} = 部件标题 / 文档标题；{{chapter}} = 该部件第一个一级标题的文字（每章开新节即可，不用 STYLEREF 域——
    域代码里的样式名要和 Word 运行时的本地化名一致，中英文 Word 不通用）。
    """
    _snapshot_master_header(ctx)
    if role.get("page_numbering") == "none":
        # 封面：不同首页 + 默认页眉清空（不替换占位符——曾把 {{chapter}} 在这里换成空串，后面各节全空）
        section.different_first_page_header_footer = True
        _fill_header(section, [])
        ctx.last_header_key = None
        return
    title = str(part.title or part.label or manifest.title)
    chapter = chapter or (role.get("title") or "")
    key = (title, chapter)
    hdr = section.header
    has_placeholder = any(
        ("{{part}}" in r.text or "{{chapter}}" in r.text) for p in hdr.paragraphs for r in p.runs
    )
    if not has_placeholder and ctx.last_header_key == key:
        return  # 共享上一节的页眉即可
    if hdr.is_linked_to_previous or not has_placeholder:
        _fill_header(section, ctx.master_header)
    for p in section.header.paragraphs:
        for r in p.runs:
            if "{{part}}" in r.text:
                r.text = r.text.replace("{{part}}", title)
            if "{{chapter}}" in r.text:
                r.text = r.text.replace("{{chapter}}", chapter)
    ctx.last_header_key = key


def _cover(ctx: RenderContext, manifest, profile: Profile, styles: dict) -> None:
    cover_cfg = profile.data.get("cover", {})
    meta = manifest.meta or {}
    title_key = cover_cfg.get("title_key", "title")
    p = _add_par(ctx, "cover.title")
    p.add_run(str(meta.get(title_key) or manifest.title or ""))
    for f in cover_cfg.get("fields", []):
        val = meta.get(f["key"])
        if val is None or val == "":
            if f["key"] == "date":
                import datetime

                val = datetime.date.today().isoformat()
            else:
                continue
        # label：渲染成"标签：值"（比赛封面是"作品名称：…"这种带标签的固定字段）；
        # 值是列表 → 每项一段（队员两行）。标签与值同段，不另起段落。
        label = f.get("label")
        vals = val if isinstance(val, list) else [val]
        for k, v in enumerate(vals):
            q = _add_par(ctx, f.get("style", "cover.field"))
            if label and k == 0:
                q.add_run(f"{label}{f.get('label_sep', '：')}")
            elif label:
                q.add_run(" " * len(label))
            q.add_run(str(v))


def _prepare_bibliography(project, parsed, profile, collector) -> list[tuple[str, str]]:
    """顺序编码制：按正文首次引用顺序编号；未被引用的条目排在后面（并报 BIB/UNUSED 由 lint 负责）。"""
    from ..md.model import Cite

    order: list[str] = []
    for _part, d in parsed:
        for inl in iter_inlines(d.blocks):
            if isinstance(inl, Cite):
                for k in inl.keys:
                    if k not in order:
                        order.append(k)
    by_key = project.references.by_key if project.references else {}
    refs = []
    for k in order:
        if k in by_key:
            refs.append(by_key[k])
        else:
            collector.add(
                Diagnostic(
                    "BIB/UNKNOWN-KEY",
                    get("BIB/UNKNOWN-KEY").default,
                    f"引用的文献 key 不存在：{k}",
                    expected="references.toml 中存在该 key",
                )
            )
    for k, r in by_key.items():
        if k not in order:
            refs.append(r)
    lang = "zh" if str(project.manifest.language).startswith("zh") else "en"
    return format_references_gbt7714(refs, lang=lang)


def _bibliography(ctx: RenderContext, profile: Profile, styles: dict, entries, role) -> None:
    if role.get("title"):
        p = _add_par(ctx, "part.heading")
        p.add_run(role["title"])
    for i, (_key, text) in enumerate(entries, 1):
        par = _add_par(ctx, "bibliography")
        par.add_run(f"[{i}] {text}")


def _toc(ctx: RenderContext, profile: Profile, styles: dict, role) -> None:
    """目录：标题 + TOC 域（Word 打开后更新；build --pdf 时由 Word COM 的 TablesOfContents.Update() 刷新）。"""
    if role.get("title"):
        p = _add_par(ctx, "toc.title")
        p.add_run(role["title"])
    depth = role.get("toc_level", 3)
    par = ctx.doc.add_paragraph()
    add_field(par, f'TOC \\o "1-{depth}" \\h \\z \\u', display="（目录在 Word 中打开后按 F9 更新）")


def _unused(*_):  # pragma: no cover
    return None
