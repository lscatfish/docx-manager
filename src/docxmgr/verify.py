"""verify：三级验收（ADR 005）。source（复用 lint）/ docx（OOXML 结构）/ pdf（已知后端导出）。

三个级别分开报告、不互相替代；报告始终有"未验证项"一栏。只读，不改任何文件。
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from docx.oxml.ns import qn

from . import rules_builtin
from .diagnostics import Collector, Diagnostic, Location, Severity
from .md.model import Document, Equation, Figure, FigureGroup
from .render.docx_writer import layout_table_kind


@dataclass
class VerifyResult:
    docx: Path | None = None
    pdf: Path | None = None
    backend: str | None = None  # word-16.x / libreoffice-x / None
    levels_run: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    pages: int | None = None

    @property
    def pdf_verified(self) -> bool:
        return self.backend is not None and self.pdf is not None


def _lvl(project, rid: str) -> Severity | None:
    eff = project.rules.get(rid)
    if eff is None:
        return None
    lv = getattr(eff.level, "value", eff.level)
    if lv == "off" or rules_builtin.STATUS.get(rid) != "active":
        return None
    return Severity(lv)


def _add(
    c: Collector,
    project,
    rid: str,
    msg: str,
    *,
    loc: Location | None = None,
    expected=None,
    suggestion=None,
    snippet=None,
):
    lv = _lvl(project, rid)
    if lv is None:
        return
    c.add(
        Diagnostic(
            rid, lv, msg, location=loc, expected=expected, suggestion=suggestion, context=snippet
        )
    )


# ---------------- 位置坐标（ADR 006：三级各有各的坐标）----------------
#
# 产物级诊断不用源稿的 file:line——它的自然坐标是 OOXML 部件 + xpath，PDF 级是页码。
# Location 本来就为此设计了 part / xpath / page 三个字段，__str__ 会渲染成
#   docx:word/document.xml#/w:p[21]   或   pdf:page3
# 以前 verify 从不构造 Location，21 条规则的诊断全是 <no location>——用户得自己在整份文档里找。
DOC = "word/document.xml"
STYLES = "word/styles.xml"


def _doc_loc(kind: str, idx: int) -> Location:
    """body 的第 idx 个 w:p / w:tbl（1 起）。"""
    return Location(part=DOC, xpath=f"/w:document/w:body/w:{kind}[{idx}]")


def _doc_part_loc(part: str = DOC, *, xpath: str | None = None) -> Location:
    """文档级/关系级：只给部件，不指具体节点。"""
    return Location(part=part, xpath=xpath)


def _spec_name(project) -> str:
    """清单里登记的模板规格文件名（template.spec）；没有就泛称。不假设项目用样例的文件名。"""
    spec = (
        getattr(project.manifest, "template_spec", None)
        if getattr(project, "manifest", None)
        else None
    )
    return str(spec) if spec else "（清单 template.spec 指向的文件）"


def _style_loc(style_id: str) -> Location:
    return Location(part=STYLES, xpath=f'/w:styles/w:style[@w:styleId="{style_id}"]')


def _pdf_loc(page: int) -> Location:
    return Location(page=page)


def _body_index_map(d) -> dict[int, int]:
    """python-docx 段落/表格对象 → 它在 body 里的同类序号（1 起）。

    不能用 enumerate(d.paragraphs)：那不含表格内段落，但也不含 body 里的 w:tbl，
    序号与 /w:body/w:p[N] 对不上。按 body 子元素实际顺序数。
    """
    out: dict[int, int] = {}
    pi = ti = 0
    for el in d.element.body:
        if el.tag == qn("w:p"):
            pi += 1
            out[id(el)] = ("p", pi)
        elif el.tag == qn("w:tbl"):
            ti += 1
            out[id(el)] = ("tbl", ti)
    return out


# ---------------- DOCX 级 ----------------


def verify_docx(
    docx_path: Path, project, docs: list[tuple[object, Document]], c: Collector
) -> dict:
    """对构建产物做 OOXML 结构检查。返回统计供报告。"""
    import docx

    d = docx.Document(str(docx_path))
    z = zipfile.ZipFile(docx_path)
    document_xml = z.read("word/document.xml").decode("utf-8")
    styles_xml = z.read("word/styles.xml").decode("utf-8")
    stats = {"paragraphs": 0, "tables": 0, "omml": 0, "images": 0, "styles_used": set()}
    body_idx = _body_index_map(d)

    def ploc(p) -> Location:
        kind, n = body_idx.get(id(p._p), ("p", 0))
        return _doc_loc(kind, n) if n else _doc_part_loc()

    # 1. 样式映射完整：profile [styles] 的值都应在 styles.xml 里（template check 已查模板；这里查产物）
    mapped = set()
    styles_cfg = project.profile.data.get("styles", {})
    for v in styles_cfg.values():
        if isinstance(v, str):
            mapped.add(v)
        elif isinstance(v, dict):
            mapped.update(x for x in v.values() if isinstance(x, str))
    # profile [styles] 写的是样式**显示名**（如 "Heading 1"）；styles.xml 里 w:name 可能小写（"heading 1"）。
    # 按 w:name 不区分大小写比对；styleId（"Heading1"）不是匹配键。
    defined_names = {n.lower() for n in re.findall(r'<w:name w:val="([^"]+)"', styles_xml)}
    for name in sorted(mapped):
        if name.lower() not in defined_names:
            _add(
                c,
                project,
                "DOCX/STYLE-MISSING",
                f"产物缺少样式 {name!r}",
                expected="profile [styles] 映射的样式在基准模板中存在",
                loc=_doc_part_loc(STYLES),
            )

    # 2. 逐段：样式使用、空段、软回车、直接格式
    style_used: set[str] = set()
    empty_run = 0
    paras = list(d.paragraphs)
    stats["paragraphs"] = len(paras)
    for i, p in enumerate(paras):
        sid = p.style.style_id if p.style is not None else ""
        style_used.add(sid)
        has_text = (
            bool(p.text.strip())
            or bool(p._p.findall(".//" + qn("w:drawing")))
            or bool(p._p.findall(".//" + qn("m:oMath")))
        )
        if not has_text:
            empty_run += 1
        else:
            if empty_run >= 2:
                _add(
                    c,
                    project,
                    "DOCX/EMPTY-PARA-RUN",
                    f"第 {i - empty_run + 1}–{i} 段：连续 {empty_run} 个空段垫行",
                    suggestion="用样式的段前后距控制留白，不要插空段",
                    loc=ploc(paras[i - empty_run]),
                )
            empty_run = 0
        # 软回车：正文/列表/题注样式里出现 w:br（非 page）就是拿软回车垫行。
        # 例外：封面字段（有意分行）、代码块（代码本来就多行）、公式编号行（子式 (a)/(b) 同段分行是设计）
        brs = [
            b
            for b in p._p.findall(".//" + qn("w:br"))
            if b.get(qn("w:type")) not in ("page", "column")
        ]
        br_ok_styles = (
            "CoverField",
            "CoverTitle",
            "CoverSubtitle",
            "CodeBlock",
            "EquationNumber",
            "Equation",
        )
        if brs and sid not in br_ok_styles and p.text.strip():
            _add(
                c,
                project,
                "DOCX/SOFT-RETURN",
                f"段落含 {len(brs)} 个软回车（w:br）：{p.text[:30]!r}",
                suggestion="拆成两段，或用列表",
                loc=ploc(p),
            )
        # 直接格式：字符/段落属性应一律经样式（ADR 004 §）；只允许几何量
        # 例外：引用上标 [1]（w:vertAlign）与行内代码（CodeChar 字符样式）是语义性的，不算漂移
        text_styles = {
            "BodyText",
            "Heading1",
            "Heading2",
            "Heading3",
            "Heading4",
            "FigureCaption",
            "TableCaption",
            "TableText",
            "TableHeader",
        }
        if sid in text_styles:
            for r in p.runs:
                rpr = r._r.rPr
                if rpr is not None and any(
                    rpr.find(qn(t)) is not None
                    for t in ("w:sz", "w:b", "w:i", "w:rFonts", "w:u", "w:color")
                ):
                    _add(
                        c,
                        project,
                        "DOCX/DIRECT-FORMAT",
                        f"正文样式 {sid} 的 run 带直接字符格式：{r.text[:30]!r}",
                        expected="格式经样式施加（ADR 004）",
                        loc=ploc(p),
                    )
                    break
        # 上下标：w:vertAlign 冒充**数学**上下标。例外：带 Citation/超链接字符样式的 run（GB/T 7714 上标引用 [1]）
        # 与脚注引用是语义性的；只报正文里裸的 vertAlign
        for r in p.runs:
            rpr = r._r.rPr
            if rpr is None or rpr.find(qn("w:vertAlign")) is None:
                continue
            rstyle = rpr.find(qn("w:rStyle"))
            sname = rstyle.get(qn("w:val")) if rstyle is not None else ""
            if sname in ("Citation", "FootnoteReference", "Hyperlink"):
                continue
            _add(
                c,
                project,
                "DOCX/TEXT-SUBSCRIPT",
                f"用 w:vertAlign 冒充上下标：{r.text[:30]!r}（样式 {sid}）",
                expected="数学上下标用 $x_i$（OMML）；引用上标用 Citation 字符样式",
                loc=ploc(p),
            )
            break

    stats["styles_used"] = style_used
    # 未映射的样式：产物里的段落样式 styleId → w:name，再和 profile [styles] 的值（不区分大小写）比。
    # 不维护硬编码白名单——渲染器用到的每个段落样式都应由 profile [styles] 命名，否则就是漂移。
    # 只排除 Word 内置的 Normal 与字符样式（Header/Footer 由 profile 的 header/footer 键映射）。
    id2name = dict(
        re.findall(r'<w:style [^>]*w:styleId="([^"]+)"[^>]*>\s*<w:name w:val="([^"]+)"', styles_xml)
    )
    para_style_ids = set(
        re.findall(r'<w:style [^>]*w:type="paragraph"[^>]*w:styleId="([^"]+)"', styles_xml)
    )
    mapped_names = {m.lower() for m in mapped}
    unmapped = []
    for sid_ in sorted(style_used):
        if sid_ in ("Normal", "") or sid_ not in para_style_ids:
            continue
        nm = id2name.get(sid_, sid_)
        if nm.lower() not in mapped_names:
            unmapped.append((nm, sid_))
    for nm, sid_ in unmapped:
        _add(
            c,
            project,
            "DOCX/UNMAPPED-STYLE",
            f"文档使用了 profile [styles] 未映射的段落样式 {nm!r}（styleId {sid_!r}）",
            loc=_style_loc(sid_),
        )

    # 3. eastAsia 字体
    for sid in sorted(style_used):
        m = re.search(rf'<w:style [^>]*w:styleId="{re.escape(sid)}".*?</w:style>', styles_xml, re.S)
        if (
            m
            and "<w:rFonts" in m.group(0)
            and "w:eastAsia=" not in m.group(0)
            and "eastAsiaTheme" not in m.group(0)
        ):
            _add(
                c,
                project,
                "DOCX/EASTASIA-FONT",
                f"样式 {sid!r} 未显式设置 eastAsia 字体",
                suggestion=f"在模板规格 {_spec_name(project)} 的 [[styles]] 为该样式设 eastAsia",
                loc=_style_loc(sid),
            )

    # 4. 表格：三线表边框、重复表头、列宽
    tbl_cfg = project.profile.data.get("layout", {}).get("table", {})
    exp_top = int(tbl_cfg.get("border_top_eighth_pt", 12))
    exp_bottom = int(tbl_cfg.get("border_bottom_eighth_pt", 12))
    exp_inner = int(tbl_cfg.get("border_inner_eighth_pt", 6))
    tables = d.tables
    stats["tables"] = len(tables)
    for ti, t in enumerate(tables, 1):
        if layout_table_kind(t) is not None:
            continue  # 布局表格（图组并排）：不是内容表格，不查三线表 / 表头
        tloc = _doc_loc("tbl", ti)

        # 三线表的真实线宽在**单元格**边框（tcBorders）上：首行单元格的 top = 顶线，首行单元格的 bottom = 表头下线，
        # 末行单元格的 bottom = 底线；表级 tblBorders 全 nil 是正常做法。竖线不应出现在任何单元格上。
        def _cell_sz(tc, side):
            tcPr = tc.find(qn("w:tcPr"))
            if tcPr is None:
                return None, None
            b = tcPr.find(qn("w:tcBorders"))
            if b is None:
                return None, None
            el = b.find(qn(f"w:{side}"))
            if el is None:
                return None, None
            return el.get(qn("w:val")), (int(el.get(qn("w:sz"))) if el.get(qn("w:sz")) else None)

        problems = []
        if not t.rows:
            continue
        first_tcs = t.rows[0]._tr.findall(qn("w:tc"))
        last_tcs = t.rows[-1]._tr.findall(qn("w:tc"))
        tops = {_cell_sz(tc, "top")[1] for tc in first_tcs}
        if len(tops) == 1 and tops != {exp_top}:
            problems.append(f"顶线 sz={tops}（期望 {exp_top}）")
        if len(tops) > 1:
            problems.append(f"顶线各单元格不一致 {sorted(tops, key=str)}")
        hdr_bottoms = {_cell_sz(tc, "bottom")[1] for tc in first_tcs}
        if len(hdr_bottoms) == 1 and hdr_bottoms != {exp_inner}:
            problems.append(f"表头下线 sz={hdr_bottoms}（期望 {exp_inner}）")
        bottoms = {_cell_sz(tc, "bottom")[1] for tc in last_tcs}
        if len(bottoms) == 1 and bottoms != {exp_bottom}:
            problems.append(f"底线 sz={bottoms}（期望 {exp_bottom}）")
        # 竖线：任何单元格 left/right 为 single
        for ri, row in enumerate(t.rows):
            for tc in row._tr.findall(qn("w:tc")):
                if _cell_sz(tc, "left")[0] == "single" or _cell_sz(tc, "right")[0] == "single":
                    problems.append(f"第 {ri + 1} 行有竖线（三线表不应有）")
                    break
            else:
                continue
            break
        if problems:
            _add(
                c,
                project,
                "DOCX/TABLE-BORDER",
                f"表 {ti}：{'；'.join(problems)}",
                expected=f"顶/底 {exp_top}/8 pt，表头下线 {exp_inner}/8 pt，无竖线",
                loc=tloc,
            )
        # 表头重复
        first_row = t.rows[0]._tr if len(t.rows) else None
        if (
            first_row is not None
            and first_row.find(qn("w:trPr")) is not None
            and first_row.find(qn("w:trPr")).find(qn("w:tblHeader")) is None
            and len(t.rows) >= 2
        ):
            _add(
                c,
                project,
                "PDF/TABLE-SPLIT",
                f"表 {ti}：首行未设 tblHeader（跨页时不重复表头）",
                loc=tloc,
            )

    # 5. OMML 数量 = 源稿公式数量（含行内 $…$；每个 $…$ 渲染为一个 m:oMath）
    from .lint import _inlines_of
    from .md.model import Math

    n_eq = 0
    for _, doc in docs:
        for b in doc.blocks:
            if isinstance(b, Equation):
                # sub=True：每行一个子式，各渲染为一个 m:oMath；不依赖编号是否已填
                n_eq += len([ln for ln in b.latex.splitlines() if ln.strip()]) if b.sub else 1
            n_eq += sum(1 for i in _inlines_of(b) if isinstance(i, Math))
    n_omml = document_xml.count("<m:oMath>") + document_xml.count("<m:oMath ")
    stats["omml"] = n_omml
    if n_omml != n_eq:
        _add(
            c,
            project,
            "DOCX/OMML-COUNT",
            f"OMML 公式 {n_omml} 个，源稿公式 {n_eq} 个",
            expected="相等",
            loc=_doc_part_loc(),
        )

    # 6. 图片：真嵌入（r:embed，非 r:link）；SVG 有 svgBlip + PNG 后备
    n_fig = 0
    n_svg_src = 0
    for _, doc in docs:
        for b in doc.blocks:
            if isinstance(b, Figure):
                n_fig += 1
                if b.src_path.lower().endswith(".svg"):
                    n_svg_src += 1
            elif isinstance(b, FigureGroup):
                for f in b.items:
                    n_fig += 1
                    if f.src_path.lower().endswith(".svg"):
                        n_svg_src += 1
    blips = len(re.findall(r"<a:blip ", document_xml))
    stats["images"] = blips
    if document_xml.count("r:link=") > 0:
        _add(
            c,
            project,
            "DOCX/IMAGE-EMBEDDED",
            "有图片用 r:link 外链（未真正嵌入）",
            loc=_doc_part_loc(DOC, xpath="//a:blip[@r:id]"),
        )
    n_svg = document_xml.count("svgBlip")
    if n_svg != n_svg_src:
        _add(
            c,
            project,
            "DOCX/IMAGE-EMBEDDED",
            f"原生 SVG 数 {n_svg}，源稿 SVG 图 {n_svg_src}",
            expected="相等",
            loc=_doc_part_loc(),
        )
    media = [n for n in z.namelist() if n.startswith("word/media/")]
    if n_svg_src and not any(n.endswith(".svg") for n in media):
        _add(
            c,
            project,
            "DOCX/IMAGE-EMBEDDED",
            "源稿有 SVG 但 word/media 没有 .svg 部件",
            loc=_doc_part_loc("word/media/"),
        )

    # 7. 目录域、页码域
    toc_loc = _doc_part_loc(DOC, xpath='//w:instrText[contains(., "TOC")]')
    if "TOC \\o" not in document_xml and "TOC \\h" not in document_xml:
        _add(
            c,
            project,
            "DOCX/TOC-FIELD",
            "产物没有 TOC 域（目录是手敲的或缺失）",
            loc=_doc_part_loc(),
        )
    elif "按 F9" in document_xml:
        # 渲染器有意保留占位：不把 Word 刷新后的域写回（Word SaveAs 会重写样式表，见 backend.py）。
        # Word 打开后 F9 即刷新；这是设计，不是缺陷——只记 info 提醒交付前刷新。
        from .diagnostics import Severity as _Sev

        _add(
            c,
            project,
            "DOCX/TOC-FIELD",
            "目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）",
            suggestion="交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF",
            loc=toc_loc,
        )
        for d_ in reversed(c.items):
            if d_.rule_id == "DOCX/TOC-FIELD" and "占位" in d_.message:
                d_.severity = _Sev.INFO
                break
    footers = [n for n in z.namelist() if re.match(r"word/footer\d*\.xml", n)]
    has_page = any("PAGE" in z.read(n).decode("utf-8") for n in footers)
    if not has_page:
        _add(
            c,
            project,
            "DOCX/PAGE-FIELD",
            "页脚没有 PAGE 域",
            loc=_doc_part_loc(footers[0] if footers else "word/footer1.xml"),
        )

    # 8. 页面设置 = 模板规格（取 profile [layout.page]）
    page_cfg = project.profile.data.get("layout", {}).get("page", {})
    m_sz = re.search(r'<w:pgSz w:w="(\d+)" w:h="(\d+)"', document_xml)
    m_mar = re.search(
        r'<w:pgMar w:top="(\d+)" w:right="(\d+)" w:bottom="(\d+)" w:left="(\d+)"', document_xml
    )
    if m_sz and page_cfg.get("width_mm"):
        w_mm, h_mm = int(m_sz.group(1)) / 56.7, int(m_sz.group(2)) / 56.7
        if (
            abs(w_mm - float(page_cfg["width_mm"])) > 1
            or abs(h_mm - float(page_cfg["height_mm"])) > 1
        ):
            _add(
                c,
                project,
                "DOCX/PAGE-SETUP",
                f"纸张 {w_mm:.0f}×{h_mm:.0f} mm，规格 {page_cfg['width_mm']}×{page_cfg['height_mm']}",
                expected=f"{page_cfg['width_mm']}×{page_cfg['height_mm']} mm",
                loc=_doc_part_loc(DOC, xpath="//w:sectPr/w:pgSz"),
            )
    if m_mar and page_cfg.get("margin_mm") is not None:
        mm = page_cfg["margin_mm"]
        exp = (
            [mm] * 4
            if not isinstance(mm, dict)
            else [mm.get(k, 20) for k in ("top", "right", "bottom", "left")]
        )
        got = [int(x) / 56.7 for x in m_mar.groups()]
        if any(abs(g - e) > 1 for g, e in zip(got, exp, strict=True)):
            _add(
                c,
                project,
                "DOCX/PAGE-SETUP",
                f"页边距 {got} mm，规格 {exp}",
                expected=str(exp),
                loc=_doc_part_loc(DOC, xpath="//w:sectPr/w:pgMar"),
            )

    # 9. 外部关系：只允许 http(s) 超链接
    rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
    for tgt in re.findall(r'Target="([^"]+)"[^>]*TargetMode="External"', rels):
        if not tgt.startswith(("http://", "https://", "mailto:")):
            _add(
                c,
                project,
                "DOCX/EXTERNAL-LINK",
                f"外部关系指向非 http(s)：{tgt[:60]!r}",
                loc=_doc_part_loc("word/_rels/document.xml.rels"),
            )

    # 10. 残留修订/批注（精确标签：<w:ins 空格或 > ；<w:insH>/<w:insV> 是表格边框）
    if (
        re.search(r"<w:ins[\s>]", document_xml)
        or re.search(r"<w:del[\s>]", document_xml)
        or "<w:commentRangeStart" in document_xml
        or "word/comments.xml" in z.namelist()
    ):
        _add(
            c,
            project,
            "DOCX/TRACKED-CHANGES",
            "交付产物含修订标记或批注",
            suggestion="接受/拒绝全部修订并删除批注后再交付",
            loc=_doc_part_loc(DOC, xpath="//w:ins | //w:del | //w:commentRangeStart"),
        )

    # 11. 题注相邻：图题在下、表题在上（按段落顺序）
    _caption_adjacency(d, project, c)
    return {**stats, "styles_used": sorted(style_used)}


def _caption_adjacency(d, project, c: Collector) -> None:
    paras = d.paragraphs
    body_idx = _body_index_map(d)
    for i, p in enumerate(paras):
        sid = p.style.style_id if p.style is not None else ""
        kind, n_ = body_idx.get(id(p._p), ("p", 0))
        p_loc = _doc_loc(kind, n_) if n_ else _doc_part_loc()
        if sid == "FigureCaption":
            # 上一段应是图（drawing）或图组子题；图组总题的上一个 body 元素是布局表格（并排子图），也算相邻
            prev = paras[i - 1] if i > 0 else None
            prev_el = p._p.getprevious()
            if (
                prev_el is not None
                and prev_el.tag == qn("w:tbl")
                and layout_table_kind(prev_el) == "figure-group"
            ):
                pass
            elif prev is not None:
                psid = prev.style.style_id if prev.style is not None else ""
                if not (
                    prev._p.findall(".//" + qn("w:drawing"))
                    or psid in ("Figure", "FigureSubcaption")
                ):
                    _add(
                        c,
                        project,
                        "DOCX/CAPTION-ADJACENCY",
                        f"图题 {p.text[:30]!r} 上方不是图",
                        expected="图题在图正下方、相邻",
                        loc=p_loc,
                    )
        elif sid == "TableCaption":
            # 表题的下一个 body 元素应是表格
            nxt_el = p._p.getnext()
            if nxt_el is None or nxt_el.tag != qn("w:tbl"):
                _add(
                    c,
                    project,
                    "DOCX/CAPTION-ADJACENCY",
                    f"表题 {p.text[:30]!r} 下方不是表格",
                    expected="表题在表正上方、相邻",
                    loc=p_loc,
                )


# ---------------- PDF 级 ----------------


def verify_pdf(pdf: Path, project, c: Collector, *, backend: str) -> dict:
    """对已知后端导出的 PDF 做版面检查。需要 pypdfium2（pdf extra）。"""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    n = len(doc)
    _add(c, project, "PDF/PAGE-COUNT", f"PDF 共 {n} 页（后端 {backend}）", loc=_pdf_loc(1))
    blank = []
    for i in range(n):
        page = doc[i]
        text = page.get_textpage().get_text_range().strip()
        n_obj = sum(1 for o in page.get_objects() if o.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE)
        if not text and n_obj == 0:
            blank.append(i + 1)
    # 每页一条：一条诊断只能有一个位置，塞多页就没法逐页定位
    for pg in blank:
        _add(
            c,
            project,
            "PDF/BLANK-PAGE",
            f"第 {pg} 页空白（无文字无图）",
            suggestion="检查分页符/分节符是否多余",
            loc=_pdf_loc(pg),
        )
    # 孤标题：标题文字在本页最后一行
    headings = _heading_texts(project)
    orphan = []
    for i in range(n - 1):
        page = doc[i]
        tp = page.get_textpage()
        lines = [ln.strip() for ln in tp.get_text_range().split("\r\n") if ln.strip()]
        last = lines[-1] if lines else ""
        if any(last.startswith(h) or last == h for h in headings) and len(last) < 40:
            orphan.append(i + 1)
    for pg in orphan:
        _add(
            c,
            project,
            "PDF/ORPHAN-HEADING",
            f"孤标题（标题在本页末尾，正文在下一页）：第 {pg} 页",
            suggestion="标题样式设 keepNext",
            loc=_pdf_loc(pg),
        )
    # 字体：列出使用字体，与 profile 期望集合比对
    import contextlib

    used = set()
    for i in range(n):
        for obj in doc[i].get_objects():
            if obj.type == pdfium.raw.FPDF_PAGEOBJ_TEXT:
                with contextlib.suppress(Exception):
                    used.add(obj.font.get_base_name())
    expected = _expected_fonts(project)
    unexpected = sorted(
        f
        for f in used
        if f and not any(e.lower() in f.lower() or f.lower() in e.lower() for e in expected)
    )
    if unexpected:
        _add(
            c,
            project,
            "PDF/FONT-UNEXPECTED",
            f"PDF 用了期望集合外的字体：{unexpected}",
            expected="、".join(sorted(expected)),
            suggestion="缺字体时 Word 会回退；安装字体或改 profile 字体",
            loc=_pdf_loc(1),
        )
    return {"pages": n, "fonts": sorted(f for f in used if f)}


def _heading_texts(project) -> list[str]:
    out = []
    for cfg in project.profile.data.get("roles", {}).values():
        out.append(str(cfg.get("label", "")))
    return [h for h in out if h]


def _expected_fonts(project) -> set[str]:
    fonts = set()
    for v in project.profile.data.get("styles", {}).values():
        if isinstance(v, dict):
            for k in ("eastAsia", "latin", "font", "ascii"):
                if k in v and isinstance(v[k], str):
                    fonts.add(v[k])
        elif isinstance(v, str):
            fonts.add(v)
    fnt = project.profile.data.get("layout", {}).get("fonts", {}) or project.profile.data.get(
        "fonts", {}
    )
    if isinstance(fnt, dict):
        fonts.update(x for x in fnt.values() if isinstance(x, str))
    # 模板默认字体也算期望
    fonts.update(
        {
            "宋体",
            "Times New Roman",
            "黑体",
            "Calibri",
            "Calibri Light",
            "Cambria Math",
            "楷体",
            "等线",
            "微软雅黑",
            "SimSun",
            "SimHei",
            "KaiTi",
        }
    )
    return fonts
