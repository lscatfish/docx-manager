"""块渲染：中立模型节点 → DOCX 段落/表格。一个 RenderContext 对应一个文档。"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Length, Mm, Pt
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from .. import rules_builtin  # noqa: F401
from ..config.profile import Profile
from ..diagnostics import Collector, Diagnostic, Location
from ..md.model import (
    Block,
    Cite,
    Code,
    CodeBlock,
    Comment,
    Emph,
    Equation,
    Figure,
    FigureGroup,
    Heading,
    Inl,
    LineBreak,
    Link,
    ListBlock,
    Math,
    PageBreak,
    Para,
    Quote,
    Raw,
    RawBlock,
    SoftBreak,
    Span,
    Text,
    XRef,
    plain_text,
)
from ..md.model import Table as MdTable
from ..md.numbering import NumberingResult, xref_text
from ..rules import get
from ..timing import new_timings
from .docx_writer import (
    add_bookmark,
    add_field,
    add_tab_stop_center_at,
    add_tab_stop_right_at,
    el,
    get_or_add,
    mark_layout_table,
    run_preserve_space,
    set_cant_split,
    set_cell_borders,
    set_cell_margins,
    set_cell_width,
    set_repeat_header,
    set_table_borders_none,
    set_table_layout_fixed,
    set_vertical_alignment,
    svg_blip_run,
)
from .math import MathConverter

SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(mm|cm|px|%)?\s*$")


def bookmark_name(node_id: str) -> str:
    """稳定 ID → 合法书签名 ``_Ref_<字母数字下划线>``（≤40 字符）。

    渲染层与 review export **共用这一份**：来稿回收靶书签定位段落，两边算出的名字必须一样。
    以前 review 自己写了个只换 ':' 的版本，`eq:pass-rate` 就对不上了。
    """
    return "_Ref_" + re.sub(r"[^A-Za-z0-9_]", "_", node_id)[:36]


@dataclass
class RenderContext:
    doc: object  # python-docx Document
    profile: Profile
    project_root: Path
    part_dir: Path  # 当前 .md 所在目录（图片相对路径基准）
    numbering: NumberingResult
    collector: Collector
    math: MathConverter | None
    xref_cfg: dict
    styles: dict
    layout: dict
    next_bookmark: int = 100
    bookmark_of: dict[str, str] = field(default_factory=dict)  # id -> 书签名
    page_width: Length = field(default_factory=lambda: Mm(170))
    # 资源清单（AssetsManifest）：渲染要尊重条目的 embed / fallback；没有清单时是 None
    assets: object = None
    path_base: str = "file"  # 清单 assets.path_base：图片路径相对 .md（file）/ 项目根（root）/ assets.root（assets）
    assets_root: str = "assets"  # 清单 assets.root（path_base = "assets" 时的基准目录）
    cite_keys: dict[str, int] = field(default_factory=dict)  # 参考文献编号（由 bibliography 预填）
    cite_order: list[str] = field(default_factory=list)
    master_header: list | None = None  # 模板原始页眉的子元素快照（首次替换前；深拷贝的来源）
    last_header_key: tuple[str, str] | None = (
        None  # 上一节页眉的 (part 标题, chapter 文字)：相同则共享不断链
    )
    equations_rendered: int = 0
    cite_nodes: list[tuple[list[str], str, int]] = field(default_factory=list)  # (keys, file, line)
    current_src: object = None  # 正在渲染的块的 Src：让行内级诊断（如 MATH/NO-BACKEND）能报位置
    timings: dict[str, float] = field(
        default_factory=new_timings
    )  # 素材处理耗时累加到这里（见 timing.py）；build_project 把它并进 result.timings

    def style(self, key: str, fallback: str = "Normal") -> str:
        name = self.styles.get(key)
        if name and name in {s.name for s in self.doc.styles}:
            return name
        return fallback

    def has_style(self, key: str) -> bool:
        """profile [styles] 是否定义了该键，且文档里真有这个样式（含字符样式）。"""
        name = self.styles.get(key)
        return bool(name) and name in {s.name for s in self.doc.styles}

    def bookmark(self, node_id: str) -> str:
        """ID → 合法书签名（字母数字下划线，≤40 字符）；同一 ID 稳定。"""
        if node_id in self.bookmark_of:
            return self.bookmark_of[node_id]
        name = bookmark_name(node_id)
        self.bookmark_of[node_id] = name
        return name


# ---------------- 入口 ----------------


def render_blocks(ctx: RenderContext, blocks: list[Block], *, container=None) -> list[object]:
    """把一组块渲染到 doc（或容器，如表单元格）。返回产生的段落/表格对象列表。"""
    out = []
    for b in blocks:
        r = _render_one(ctx, b, container)
        if r is not None:
            out.append(r)
    return out


def _target_container(ctx, container):
    if container is None:
        return ctx.doc
    return container


def _add_par(
    ctx: RenderContext, style_key: str, *, container=None, text: str | None = None
) -> Paragraph:
    c = _target_container(ctx, container)
    p = c.add_paragraph(style=ctx.style(style_key))
    if text is not None:
        p.add_run(text)
    return p


# ---------------- 单个块 ----------------


def _render_one(ctx: RenderContext, b: Block, container):
    src = getattr(b, "src", None)
    if src is not None:
        ctx.current_src = src  # 行内级诊断据此报文件:行
    if isinstance(b, Heading):
        return _heading(ctx, b, container)
    if isinstance(b, Para):
        return _para(ctx, b, container)
    if isinstance(b, FigureGroup):
        return _figure_group(ctx, b, container)
    if isinstance(b, Figure):
        return _figure(ctx, b, container)
    if isinstance(b, MdTable):
        return _table(ctx, b, container)
    if isinstance(b, Equation):
        return _equation(ctx, b, container)
    if isinstance(b, ListBlock):
        return _list(ctx, b, container, depth=1)
    if isinstance(b, Quote):
        for item in b.items:
            _render_one(ctx, item, container)
        return None
    if isinstance(b, CodeBlock):
        p = _add_par(ctx, "code.block", container=container)
        lines = b.text.split("\n")
        for i, ln in enumerate(lines):
            r = p.add_run(ln)
            r.font.no_proof = True
            if i < len(lines) - 1:
                r.add_break()
        return p
    if isinstance(b, Comment):
        return None
    if isinstance(b, PageBreak):
        p = ctx.doc.add_paragraph()
        p.add_run().add_break(WD_BREAK.PAGE)
        return p
    if isinstance(b, RawBlock):
        ctx.collector.add(
            Diagnostic(
                "MD/RAW-HTML" if b.kind == "html_block" else "MD/UNSUPPORTED-BLOCK",
                get("MD/RAW-HTML" if b.kind == "html_block" else "MD/UNSUPPORTED-BLOCK").default,
                f"不支持的块（{b.kind}）：{b.raw.strip()[:60]!r}",
                location=Location(file=b.src.file, line=b.src.line_start),
            )
        )
        return None
    return None


def _heading(ctx: RenderContext, h: Heading, container) -> Paragraph:
    p = _add_par(ctx, f"heading.{h.level}", container=container)
    if h.label:
        # 分隔空格必须 xml:space=preserve，否则 Word TOC 域把它裁掉变成 "1Overview"
        run_preserve_space(p.add_run(), h.label)
    _inlines(ctx, p, h.children)
    if h.id:
        add_bookmark(p, ctx.bookmark(h.id), ctx.next_bookmark)
        ctx.next_bookmark += 1
    return p


def _para(ctx: RenderContext, para: Para, container, *, style_key: str = "body") -> Paragraph:
    # 以"关键词："/"Keywords:"开头的段落用 keywords 样式（profile 可配 keywords_prefixes）。
    # 必须用 plain_text 递归展开：源稿写的是 **关键词**：…（Emph 没有 .text，直接 join 会漏掉"关键词"）
    prefixes = ctx.profile.data.get("keywords_prefixes") or ("关键词", "Keywords", "关键字")
    text = plain_text(para.children)
    if style_key == "body" and any(text.strip().startswith(pfx) for pfx in prefixes):
        style_key = "keywords"
    p = _add_par(ctx, style_key, container=container)
    _inlines(ctx, p, para.children)
    return p


# ---------------- 行内 ----------------


def _inlines(
    ctx: RenderContext,
    p: Paragraph,
    nodes: list[Inl],
    *,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    for n in nodes:
        if isinstance(n, Text):
            r = p.add_run(n.text)
            if bold is not None:
                r.bold = bold
            if italic is not None:
                r.italic = italic
        elif isinstance(n, Emph):
            _inlines(
                ctx,
                p,
                n.children,
                bold=True if n.kind == "strong" else bold,
                italic=True if n.kind == "em" else italic,
            )
        elif isinstance(n, Span):
            # 行内片段：本任务只保证构建不坏——按子节点原样渲染，不加任何格式
            # （命名变体 / 显式键 → 合成样式是渲染任务的事，ADR 009 §3.2、§3.3）
            _inlines(ctx, p, n.children, bold=bold, italic=italic)
        elif isinstance(n, Code):
            r = p.add_run(n.text)
            r.font.name = "Consolas"
            r._r.get_or_add_rPr()
            rf = get_or_add(r._r.rPr, "w:rFonts")
            rf.set(qn("w:eastAsia"), "Consolas")
            r.font.no_proof = True
        elif isinstance(n, Math):
            if ctx.math is None:
                s = ctx.current_src
                ctx.collector.add(
                    Diagnostic(
                        "MATH/NO-BACKEND",
                        get("MATH/NO-BACKEND").default,
                        "无公式后端，行内公式按原文输出",
                        location=Location(
                            file=getattr(s, "file", None), line=getattr(s, "line_start", None)
                        )
                        if s
                        else Location(),
                    )
                )
                p.add_run(f"${n.latex}$")
            else:
                try:
                    omml = ctx.math.latex_to_omml(n.latex)
                    p._p.append(omml)
                except Exception as exc:
                    ctx.collector.add(
                        Diagnostic(
                            "MATH/CONVERT-RESIDUE",
                            get("MATH/CONVERT-RESIDUE").default,
                            f"行内公式转换失败：{exc}",
                            suggestion="检查 LaTeX 语法；或登记宏到 profile [math.macros]",
                        )
                    )
                    p.add_run(f"${n.latex}$")
        elif isinstance(n, XRef):
            _xref(ctx, p, n)
        elif isinstance(n, Cite):
            ctx.cite_nodes.append((n.keys, "", 0))
            keys = list(n.keys)
            nums = [ctx.cite_keys.get(k) for k in keys]
            if all(nums):
                txt = _cite_text(ctx, nums)
            else:
                txt = "[" + ",".join(keys) + "]"
            r = p.add_run(txt)
            if ctx.profile.data.get("citations", {}).get("superscript", True):
                # 上标经 Citation 字符样式施加（ADR 004：格式一律经样式），不写直接格式 vertAlign
                if ctx.has_style("citation"):
                    r.style = ctx.style("citation")
                else:
                    r.font.superscript = True  # 模板未定义 Citation 字符样式时的兜底
        elif isinstance(n, Link):
            r = p.add_run()
            _hyperlink(ctx, p, n.href, n.children)
        elif isinstance(n, SoftBreak):
            # 一段一逻辑块：源稿内的软换行按空格处理（中文之间不加空格）
            prev = p.runs[-1].text if p.runs else ""
            if prev and _is_cjk(prev[-1]):
                pass  # 中文间软换行不留空格
            else:
                p.add_run(" ")
        elif isinstance(n, LineBreak):
            p.add_run().add_break()
        elif isinstance(n, Raw):
            rid = _raw_rule(n.kind)
            # 行内 Raw 在模型里没有行号：位置取正在渲染的块（以前传空 Location()，
            # build 阶段因此报 <no location>，只有 lint 那一份带行号）
            s = ctx.current_src
            ctx.collector.add(
                Diagnostic(
                    rid,
                    get(rid).default,
                    f"不支持的行内内容（{n.kind}）：{n.raw[:50]!r}",
                    location=Location(file=s.file, line=s.line_start) if s else Location(),
                )
            )


def _raw_rule(kind: str) -> str:
    """行内 Raw 节点对应的规则：与 lint._inline_rules 用同一张对应关系。"""
    if kind.startswith("html"):
        return "MD/RAW-HTML"
    if kind == "inline_image":
        return "MD/INLINE-IMAGE"
    if kind == "hardbreak":
        return "MD/UNSUPPORTED-HARD-BREAK"
    return "MD/UNSUPPORTED-INLINE"


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF


def _hyperlink(ctx: RenderContext, p: Paragraph, href: str, children: list[Inl]) -> None:
    part = ctx.doc.part
    r_id = part.relate_to(
        href,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    h = el("w:hyperlink")
    h.set(qn("r:id"), r_id)
    new_run = el("w:r")
    rPr = el("w:rPr")
    rPr.append(el("w:rStyle", **{"w:val": "Hyperlink"}))
    new_run.append(rPr)
    t = el("w:t")
    # 链接文字里的行内片段也是链接文字（Span 没有自己的 text，不能只 join .text）
    t.text = plain_text(children)
    new_run.append(t)
    h.append(new_run)
    p._p.append(h)


def _xref(ctx: RenderContext, p: Paragraph, n: XRef) -> None:
    key = f"{n.kind}:{n.target}"
    target = ctx.numbering.targets.get(key)
    if target is None:
        p.add_run(n.raw)  # 编号阶段已报 XREF/UNRESOLVED
        return
    txt = xref_text(target, n.sub, ctx.xref_cfg)
    # 子式/子图：书签挂在子项上（kind:target@sub）；无子项时挂整式/整图
    bm = ctx.bookmark(f"{key}@{n.sub}" if n.sub else key)
    if ctx.xref_cfg.get(n.kind, {}).get("field", True):
        add_field(p, f"REF {bm} \\h", display=txt)
    else:
        p.add_run(txt)


def _cite_text(ctx: RenderContext, nums: list[int]) -> str:
    cfg = ctx.profile.data.get("citations", {})
    nums = sorted(set(nums))
    if (
        cfg.get("collapse_range", True)
        and len(nums) >= 3
        and nums == list(range(nums[0], nums[-1] + 1))
    ):
        return f"[{nums[0]}-{nums[-1]}]"
    return "[" + ",".join(str(n) for n in nums) + "]"


# ---------------- 图 ----------------


def _figure_size(
    ctx: RenderContext, f: Figure
) -> tuple[Length | None, Length | None, Path | None, bytes | None]:
    """解析显示尺寸；返回 (width, height, 文件路径, 原始字节)。"""
    from .assets import resolve_asset

    path, data = resolve_asset(ctx, f)
    w = h = None
    if f.width:
        m = SIZE_RE.match(f.width)
        if m:
            w = _length(m.group(1), m.group(2) or "mm", ctx.page_width)
    if f.height:
        m = SIZE_RE.match(f.height)
        if m:
            h = _length(m.group(1), m.group(2) or "mm", ctx.page_width)
    return w, h, path, data


def _length(val: str, unit: str | None, page_w: Length) -> Length:
    v = float(val)
    if unit == "mm":
        return Mm(v)
    if unit == "cm":
        return Mm(v * 10)
    if unit == "px":
        return Pt(v * 0.75)
    if unit == "%":
        return Length(int(page_w * v / 100))
    return Mm(v)


def _insert_image(
    ctx: RenderContext, p: Paragraph, f: Figure, *, max_w: Length | None = None
) -> object | None:
    from .assets import image_payload

    w, h, path, data = _figure_size(ctx, f)
    if path is None:
        return None
    payload = image_payload(ctx, f, path, data)
    if payload is None:
        return None
    run = p.add_run()
    try:
        if payload.kind == "svg":
            inline = svg_blip_run(
                run, io.BytesIO(payload.png), payload.svg, width=w, height=h, doc_part=ctx.doc.part
            )
        else:
            inline = run.add_picture(io.BytesIO(payload.data), width=w, height=h)
    except Exception as exc:
        # 图片放不进文档：内容损坏/截断、扩展名与内容不符（python-docx 按内容认格式）。
        # 这是"转换失败"类——渲染层的职责；对账层只看文件头，看不出截断。
        # 以前这里不接，整个 build 以"内部错误"退出 5。
        run._r.getparent().remove(run._r)
        ctx.collector.add(
            Diagnostic(
                "ASSET/CONVERT-FAILED",
                get("ASSET/CONVERT-FAILED").default,
                f"图片无法嵌入文档：{f.src_path}（{type(exc).__name__}）",
                expected="完整、可解码的 PNG / JPEG / SVG",
                suggestion="文件可能损坏或被截断；用看图软件打开确认，或重新导出",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None
    # 超出限宽则按比例缩
    max_w = max_w or _length(str(ctx.layout.get("figure_max_width_mm", 150)), "mm", ctx.page_width)
    max_h = _length(str(ctx.layout.get("figure_max_height_mm", 190)), "mm", ctx.page_width)
    if inline.width > max_w:
        ratio = max_w / inline.width
        inline.width, inline.height = int(inline.width * ratio), int(inline.height * ratio)
    if inline.height > max_h:
        ratio = max_h / inline.height
        inline.width, inline.height = int(inline.width * ratio), int(inline.height * ratio)
    return inline


def _caption_with_bookmark(
    ctx: RenderContext, cap: Paragraph, label: str, caption, cid: str | None
) -> None:
    """题注：编号 run + 题注文字；书签只包编号 run——REF 域回显"图1.2"而不带题注文字。

    以前书签包整段：正文 `[@fig:x]（a）中` 显示成 `图1.2 某某整机模型与原型实物（a）中`（真实项目用眼睛看
    PDF 才发现）。公式早就是只包编号 run。没有编号（label 为空）时退回包整段，引用仍有落点。
    """
    r = cap.add_run(label + " ") if label else None
    _inlines(ctx, cap, caption)
    if not cid:
        return
    name = ctx.bookmark(cid)
    if r is not None:
        _bookmark_around_run(ctx, r, name)
    else:
        add_bookmark(cap, name, ctx.next_bookmark)
        ctx.next_bookmark += 1


def _figure(ctx: RenderContext, f: Figure, container) -> Paragraph:
    p = _add_par(ctx, "figure", container=container)
    _insert_image(ctx, p, f)
    cap = _add_par(ctx, "figure.caption", container=container)
    _caption_with_bookmark(ctx, cap, f.label or "", f.caption, f.id)
    return p


def _figure_group(ctx: RenderContext, g: FigureGroup, container) -> Paragraph:
    """图组：无边框表格做并排布局，每行 per_row 张（profile [layout.figure_group].per_row，默认 2）。
    每格 = 子图段落 + 子图题段落；总题在表后。以前每行一张图上下排（注释写着"阶段 2 后期用表格实现"一直没做）。
    子图题：alt 文本若以"（a）"等开头则不再加；否则加 sublabel_pattern（默认"（{sub}）"）。"""
    per_row = max(1, int(ctx.layout.get("figure_group", {}).get("per_row", 2)))
    items = g.items
    fg_cfg = ctx.layout.get("figure_group", {})
    pat = fg_cfg.get("sublabel_pattern", "（{sub}）")
    nrows = (len(items) + per_row - 1) // per_row
    host = _target_container(ctx, container)
    tbl = host.add_table(rows=nrows, cols=per_row)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders_none(tbl)
    set_table_layout_fixed(tbl, ctx.page_width)
    mark_layout_table(tbl, "figure-group")  # verify 据此不当成内容表格（三线表 / 表题）检查
    cell_w = Length(int(ctx.page_width / per_row))
    sub_style = ctx.style("figure.subcaption")
    for i, f in enumerate(items):
        r, cidx = divmod(i, per_row)
        cell = tbl.cell(r, cidx)
        cell.width = cell_w
        p = cell.paragraphs[0]
        p.style = ctx.doc.styles[ctx.style("figure")]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _insert_image(ctx, p, f, max_w=Length(int(ctx.page_width / per_row) - Mm(6)))
        sub_par = cell.add_paragraph(style=sub_style)
        sub_par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap_text = plain_text(f.caption)  # 题注里的行内片段也是题注文字
        if not re.match(r"^\s*[（(][a-z][)）]", cap_text):
            sub_par.add_run(pat.format(sub=chr(ord("a") + i)) + " ")
        _inlines(ctx, sub_par, f.caption)
    # 不满的格子留空段落（add_table 已给每格一个空段）
    cap = _add_par(ctx, "figure.caption", container=container)
    _caption_with_bookmark(ctx, cap, g.label or "", g.caption, g.id)
    return cap


# ---------------- 表 ----------------


def _table(ctx: RenderContext, t: MdTable, container) -> Table:
    tbl_cfg = ctx.layout.get("table", {})
    nrows, ncols = 1 + len(t.rows), len(t.header[0]) if t.header else 0
    c = _target_container(ctx, container)
    if t.caption:
        cap = _add_par(ctx, "table.caption", container=container)
        _caption_with_bookmark(ctx, cap, t.label or "", t.caption, t.id)
    table = c.add_table(rows=nrows, cols=ncols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders_none(table)
    total = ctx.page_width
    set_table_layout_fixed(table, total)
    col_w = int(total / ncols) if ncols else total
    set_cell_margins(
        table,
        top_pt=tbl_cfg.get("cell_inset_pt", 3),
        bottom_pt=tbl_cfg.get("cell_inset_pt", 3),
        left_pt=tbl_cfg.get("cell_inset_pt", 3),
        right_pt=tbl_cfg.get("cell_inset_pt", 3),
    )
    # profile 的 *_eighth_pt 已是八分之一磅单位，直接作 w:sz
    top_sz = int(tbl_cfg.get("border_top_eighth_pt", 12))
    hdr_sz = int(tbl_cfg.get("border_header_eighth_pt", 6))
    bot_sz = int(tbl_cfg.get("border_bottom_eighth_pt", 12))
    total_kw = tbl_cfg.get("total_row_keyword", "合计")

    def fill(row, cells, style_key, is_header, is_last):
        for j, md_cell in enumerate(cells):
            cell_nodes = md_cell.children  # Cell：开头可有属性组 {colspan=2 …}，属性暂不应用
            cell = row.cells[j]
            set_cell_width(cell, Length(col_w))
            set_vertical_alignment(cell, "center")
            par = cell.paragraphs[0]
            par.style = ctx.doc.styles[ctx.style(style_key)]
            if not is_header and j < len(t.aligns or []) and t.aligns[j]:
                par.alignment = {
                    "left": WD_ALIGN_PARAGRAPH.LEFT,
                    "center": WD_ALIGN_PARAGRAPH.CENTER,
                    "right": WD_ALIGN_PARAGRAPH.RIGHT,
                }[t.aligns[j]]
            if not is_header and t.aligns and j < len(t.aligns) and t.aligns[j] is None:
                par.alignment = (
                    WD_ALIGN_PARAGRAPH.LEFT
                    if _cell_is_text(cell_nodes)
                    else WD_ALIGN_PARAGRAPH.CENTER
                )
            _inlines(ctx, par, cell_nodes)
            if is_header:
                set_cell_borders(cell, top=top_sz, bottom=hdr_sz)
            else:
                set_cell_borders(cell, bottom=bot_sz if is_last else None)

    hdr = table.rows[0]
    fill(hdr, t.header[0], "table.header", True, len(t.rows) == 0)
    set_repeat_header(hdr)
    set_cant_split(hdr)
    for i, row_cells in enumerate(t.rows):
        row = table.rows[i + 1]
        is_total = (
            any(total_kw in plain_text(row_cells[0].children) for _ in [0]) if row_cells else False
        )
        if is_total:
            for j in range(ncols):
                set_cell_borders(row.cells[j], top=int(tbl_cfg.get("total_row_top_eighth_pt", 6)))
        fill(row, row_cells, "table.text", False, i == len(t.rows) - 1)
        set_cant_split(row)
    # 表后留一点空段，避免与下一题注粘连（样式 space_after 已有；此处不加空段）
    return table


def _cell_is_text(nodes: list[Inl]) -> bool:
    txt = plain_text(nodes).strip()
    return bool(txt) and not re.fullmatch(r"[-+−]?\d[\d,.\s]*%?", txt)


# ---------------- 公式 ----------------


def _bookmark_around_run(ctx: RenderContext, run: Run, name: str) -> None:
    """书签只包住这一个 run（公式编号），这样 REF 域只回显编号而不带公式本体。"""
    bid = ctx.next_bookmark
    ctx.next_bookmark += 1
    start = el("w:bookmarkStart", **{"w:id": bid, "w:name": name})
    end = el("w:bookmarkEnd", **{"w:id": bid})
    run._r.addprevious(start)
    run._r.addnext(end)


def _equation(ctx: RenderContext, e: Equation, container) -> Paragraph:
    p = _add_par(ctx, "equation", container=container)
    # 居中制表位 + 右制表位：公式居中、编号靠右
    add_tab_stop_center_at(p, Length(int(ctx.page_width / 2)))
    add_tab_stop_right_at(p, ctx.page_width)
    num_style = ctx.doc.styles[ctx.style("equation.number")]
    if ctx.math is None:
        ctx.collector.add(
            Diagnostic(
                "MATH/NO-BACKEND",
                get("MATH/NO-BACKEND").default,
                "无公式后端",
                location=Location(file=e.src.file, line=e.src.line_start),
            )
        )
        p.add_run("$$" + e.latex + "$$")
        return p

    def emit_number(label: str, bm_key: str) -> None:
        p.add_run("\t")
        r = p.add_run(label)
        r.style = num_style
        if bm_key:
            _bookmark_around_run(ctx, r, ctx.bookmark(bm_key))

    try:
        if e.sub:
            lines = [ln for ln in e.latex.split("\n") if ln.strip()]
            for i, ln in enumerate(lines):
                if i > 0:
                    p.add_run().add_break()
                p.add_run("\t")
                p._p.append(ctx.math.latex_to_omml(ln))
                lbl = e.label[i] if isinstance(e.label, list) else str(e.label)
                sub = chr(ord("a") + i)
                if e.id:
                    # 每个子式各一个书签（@a/@b）；整式书签（无 @）也挂在 (a) 上，供 [@eq:x] 整体引用
                    p.add_run("\t")
                    r = p.add_run(lbl)
                    r.style = num_style
                    _bookmark_around_run(ctx, r, ctx.bookmark(f"{e.id}@{sub}"))
                    if i == 0:
                        _bookmark_around_run(ctx, r, ctx.bookmark(e.id))
                else:
                    emit_number(lbl, "")
        else:
            p.add_run("\t")
            omml = ctx.math.latex_to_omml(e.latex)
            residue = ctx.math.has_residue(omml)
            if residue:
                ctx.collector.add(
                    Diagnostic(
                        "MATH/CONVERT-RESIDUE",
                        get("MATH/CONVERT-RESIDUE").default,
                        f"公式转换残留 {residue!r}：{e.latex[:50]}",
                        location=Location(file=e.src.file, line=e.src.line_start),
                    )
                )
            p._p.append(omml)
            emit_number(e.label or "", e.id or "")
    except Exception as exc:
        ctx.collector.add(
            Diagnostic(
                "MATH/CONVERT-RESIDUE",
                get("MATH/CONVERT-RESIDUE").default,
                f"公式转换失败：{type(exc).__name__}: {str(exc)[:80]}",
                expected="latex2mathml 支持的 LaTeX 子集",
                suggestion="检查语法；aligned 等环境会回退为 matrix",
                location=Location(file=e.src.file, line=e.src.line_start),
            )
        )
        p.add_run("\t" + e.latex + "\t" + (e.label or ""))
    ctx.equations_rendered += 1
    return p


# ---------------- 列表 ----------------


def _list(ctx: RenderContext, lst: ListBlock, container, *, depth: int) -> list[Paragraph]:
    max_depth = int(ctx.profile.data.get("list", {}).get("max_depth", 3))
    style_key = "list.ordered" if lst.ordered else "list.bullet"
    if depth > max_depth:
        style_key = "list.bullet"  # 超过最大深度统一用无序
    out = []
    for item_blocks in lst.items:
        first = True
        for ib in item_blocks:
            if isinstance(ib, Para):
                p = _add_par(ctx, style_key if first else "body", container=container)
                _inlines(ctx, p, ib.children)
                out.append(p)
                first = False
            elif isinstance(ib, ListBlock):
                out.extend(_list(ctx, ib, container, depth=depth + 1))
            else:
                _render_one(ctx, ib, container)
    return out
