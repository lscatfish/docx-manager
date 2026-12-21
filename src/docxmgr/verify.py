"""verify：三级验收（ADR 005）。source（复用 lint）/ docx（OOXML 结构）/ pdf（已知后端导出）。

三个级别分开报告、不互相替代；报告始终有"未验证项"一栏。只读，不改任何文件。

产物级怎么认段落：按**生效 profile 的 [styles]**。语义键（body / figure.caption / heading.3 …）映射到
样式显示名，再与产物 styles.xml 里的 w:name 不区分大小写比对。不认 styleId——那是模板生成工具起的
内部编号（内置基准模板恰好是 "FigureCaption"，换个模板就是别的）。以前写死一组内置模板的 styleId，
换个样式名的模板上逐段规则就静默跳过；允许 w:br 的样式、带上标的引用样式也是写死的，于是代码块被
误报软回车、带显式 vertAlign 的引用上标被误报成直接上下标（H6：核心包不认识具体模板）。
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx.oxml.ns import nsmap, qn

from . import rules_builtin
from .assets import project_fonts
from .diagnostics import Collector, Diagnostic, Location, Severity
from .md.model import Document, Equation, Figure, FigureGroup
from .render.docx_writer import layout_table_kind

DOC = "word/document.xml"
STYLES = "word/styles.xml"
TOC_XPATH = '//w:instrText[contains(., "TOC")]'

# 逐段规则按语义键（profile [styles] 的键）认段落。
DIRECT_FORMAT_KEYS = ("body", "figure.caption", "table.caption", "table.text", "table.header")
DIRECT_FORMAT_GROUPS = ("heading.",)  # heading.1 … heading.N
# 允许 w:br 的样式：代码本来就多行；子式 (a)(b) 同段分行是设计；封面字段有意分行。
SOFT_RETURN_OK_KEYS = ("code.block", "equation", "equation.number")
SOFT_RETURN_OK_GROUPS = ("cover.",)
HEADING_GROUPS = ("heading.",)
HEADING_KEYS = ("part.heading",)

# 目录占位与 PDF 的关系取决于后端：Word 导出时在内存里刷新全部域与目录（不写回 .docx）；
# LibreOffice 不刷新；没有已知后端导出的 PDF 就无从谈起。调用方按事实选一句，写进 DOCX/TOC-FIELD。
TOC_PDF_REFRESHED = "PDF 已由后端刷新"
TOC_PDF_NOT_REFRESHED = "PDF 未刷新：LibreOffice 后端不更新目录，PDF 里的目录仍是占位"
TOC_PDF_UNVERIFIED = "PDF 目录未验：没有已知后端导出的 PDF"
TOC_REFRESHING_BACKENDS = ("word",)

# 版面级：文字行按基线聚拢的容差、版心带（页边距）的容差，单位磅。
_LINE_TOL_PT = 3.0
_BAND_TOL_PT = 3.0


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
#   docx:word/document.xml#/w:document/w:body/w:p[21]   或   pdf:page3
# 能指到节点（或节点集合）的检查带 xpath；对账数量、缺部件这类没有单个节点可指的只给部件。


def _doc_loc(xpath: str | None = None, part: str = DOC) -> Location:
    return Location(part=part, xpath=xpath)


def _style_loc(style_id: str) -> Location:
    return Location(part=STYLES, xpath=f'/w:styles/w:style[@w:styleId="{style_id}"]')


def _pdf_loc(page: int) -> Location:
    return Location(page=page)


def _spec_name(project) -> str:
    """清单里登记的模板规格文件名（template.spec）；没有就泛称。不假设项目用样例的文件名。"""
    spec = (
        getattr(project.manifest, "template_spec", None)
        if getattr(project, "manifest", None)
        else None
    )
    return str(spec) if spec else "（清单 template.spec 指向的文件）"


_PREFIX_OF = {uri: prefix for prefix, uri in nsmap.items()}


def _local_name(el) -> str:
    """元素名写成 xpath 里的带前缀形式：{…main}p → "w:p"。"""
    tag = str(el.tag)
    if tag.startswith("{"):
        uri, local = tag[1:].split("}", 1)
        prefix = _PREFIX_OF.get(uri)
        return f"{prefix}:{local}" if prefix else local
    return tag


def _xpath(el, root) -> str:
    """root 到 el 的绝对 xpath：同标签的兄弟按出现顺序编号（1 起）。

    表格单元格里的段落是 /w:document/w:body/w:tbl[2]/w:tr[1]/w:tc[3]/w:p[1]，嵌套表格再往下走一层。
    """
    steps = []
    cur = el
    while cur is not None and cur is not root:
        parent = cur.getparent()
        pos = [x for x in parent if x.tag == cur.tag].index(cur) + 1
        steps.append(f"{_local_name(cur)}[{pos}]")
        cur = parent
    top = root.getparent()  # w:body 的上一级是 w:document：坐标从它写起
    head = f"/{_local_name(top)}" if top is not None else ""
    return head + "/" + _local_name(root) + (("/" + "/".join(reversed(steps))) if steps else "")


# ---------------- 样式索引：profile [styles] × 产物 styles.xml ----------------


@dataclass(frozen=True)
class StyleIndex:
    """产物里的样式表，按生效 profile 的 [styles] 归到语义键上。"""

    name_of: dict[str, str]  # styleId → w:name
    element_of: dict[str, object]  # styleId → <w:style>
    paragraph_ids: frozenset[str]  # type="paragraph" 的 styleId
    default_paragraph_id: str
    superscript_ids: frozenset[str]  # 自身 rPr 带 w:vertAlign 的样式：上标是样式给的
    keys_of_name: dict[str, tuple[str, ...]]  # w:name（小写）→ 映射到它的语义键
    mapped_names: frozenset[str]  # profile [styles] 的样式名（小写）

    def keys(self, style_id: str) -> frozenset[str]:
        name = self.name_of.get(style_id, style_id).lower()
        return frozenset(self.keys_of_name.get(name, ()))

    def is_any(self, style_id: str, *keys: str) -> bool:
        return bool(self.keys(style_id).intersection(keys))

    def in_group(self, style_id: str, *prefixes: str) -> bool:
        return any(k.startswith(prefix) for k in self.keys(style_id) for prefix in prefixes)

    def name(self, style_id: str) -> str:
        return self.name_of.get(style_id, style_id)


def _style_index(d, project) -> StyleIndex:
    keys_of_name: dict[str, list[str]] = {}
    mapped: set[str] = set()
    for key, v in (getattr(project.profile, "data", {}) or {}).get("styles", {}).items():
        if isinstance(v, str):
            # profile [styles] 写的是样式显示名（如 "Heading 1"）；styles.xml 里 w:name 可能小写
            # （"heading 1"）。按 w:name 不区分大小写比对；styleId（"Heading1"）不是匹配键。
            mapped.add(v.lower())
            keys_of_name.setdefault(v.lower(), []).append(str(key))
        elif isinstance(v, dict):
            # 值是子表的旧写法：只认得出样式名，认不出语义键
            mapped.update(x.lower() for x in v.values() if isinstance(x, str))
    name_of: dict[str, str] = {}
    element_of: dict[str, object] = {}
    paragraph_ids: set[str] = set()
    default_paragraph_id = "Normal"
    superscript_ids: set[str] = set()
    for st in d.styles.element.findall(qn("w:style")):
        sid = st.get(qn("w:styleId")) or ""
        name_el = st.find(qn("w:name"))
        name_of[sid] = (name_el.get(qn("w:val")) if name_el is not None else None) or sid
        element_of[sid] = st
        if st.get(qn("w:type"), "paragraph") == "paragraph":
            paragraph_ids.add(sid)
            if st.get(qn("w:default")) in ("1", "true"):
                default_paragraph_id = sid
        rpr = st.find(qn("w:rPr"))
        if rpr is not None and rpr.find(qn("w:vertAlign")) is not None:
            superscript_ids.add(sid)
    return StyleIndex(
        name_of=name_of,
        element_of=element_of,
        paragraph_ids=frozenset(paragraph_ids),
        default_paragraph_id=default_paragraph_id,
        superscript_ids=frozenset(superscript_ids),
        keys_of_name={k: tuple(v) for k, v in keys_of_name.items()},
        mapped_names=frozenset(mapped),
    )


# ---------------- 段落 / 表格遍历 ----------------

_P, _TBL, _TC = qn("w:p"), qn("w:tbl"), qn("w:tc")


def _style_id_of(p, default_id: str) -> str:
    ppr = p.find(qn("w:pPr"))
    if ppr is not None:
        ps = ppr.find(qn("w:pStyle"))
        if ps is not None and ps.get(qn("w:val")):
            return ps.get(qn("w:val"))
    return default_id


def _text_of(el) -> str:
    return "".join(t.text or "" for t in el.iter(qn("w:t")))


def _runs_of(p) -> list:
    """段落里的 w:run。不含图里文本框（w:txbxContent）里的——那是图的内部，不是这一段的文字。"""
    in_box: set[int] = set()
    for box in p.iter(qn("w:txbxContent")):
        in_box.update(id(x) for x in box.iter())
    return [r for r in p.iter(qn("w:r")) if id(r) not in in_box]


def _has_content(p) -> bool:
    return (
        bool(_text_of(p).strip())
        or p.find(".//" + qn("w:drawing")) is not None
        or p.find(".//" + qn("m:oMath")) is not None
    )


def _containers(body) -> list:
    """正文与所有表格单元格（含嵌套表格的单元格），文档顺序。每个容器各自是一串段落 / 表格。"""
    return [body, *body.iter(_TC)]


def _blocks(container) -> list:
    """容器的直接块子元素：段落与表格（其它一律忽略）。"""
    return [k for k in container if k.tag in (_P, _TBL)]


# ---------------- DOCX 级 ----------------


def verify_docx(
    docx_path: Path,
    project,
    docs: list[tuple[object, Document]],
    c: Collector,
    *,
    pdf_note: str = TOC_PDF_UNVERIFIED,
    toc_suggestion: str = "交付 .docx 前在 Word 里 Ctrl+A → F9 并保存",
) -> dict:
    """对构建产物做 OOXML 结构检查。返回统计供报告（含标题文字，版面级的孤标题检查要用）。

    ``pdf_note`` / ``toc_suggestion``：目录占位那条 info 括号里的话与建议——PDF 里的目录到底
    刷新了没有，只有调用方知道（它知道这份 PDF 是谁导出的）。
    """
    import docx

    d = docx.Document(str(docx_path))
    z = zipfile.ZipFile(docx_path)
    document_xml = z.read(DOC).decode("utf-8")
    idx = _style_index(d, project)
    body = d.element.body
    stats: dict = {
        "paragraphs": 0,
        "tables": 0,
        "omml": 0,
        "images": 0,
        "styles_used": set(),
        "headings": [],
    }

    # 1. 样式映射完整：profile [styles] 的值都应在 styles.xml 里（template check 已查模板；这里查产物）
    defined = {n.lower() for n in idx.name_of.values()}
    for name in sorted(idx.mapped_names):
        if name not in defined:
            _add(
                c,
                project,
                "DOCX/STYLE-MISSING",
                f"产物缺少样式 {name!r}",
                expected="profile [styles] 映射的样式在基准模板中存在",
                loc=_doc_loc(part=STYLES),
            )

    # 2. 逐段：正文顶层段落 + 表格单元格里的段落（含嵌套表格）。
    #    空段堆叠按容器各自数（单元格之间、段落与表格之间不算"连续"）；题注相邻看同一容器里的相邻块。
    style_used: set[str] = set()
    for container in _containers(body):
        blocks = _blocks(container)
        empty_run: list = []  # 当前连续的空段元素
        for j, el in enumerate(blocks):
            if el.tag == _TBL:
                _empty_run_report(empty_run, body, project, c)
                empty_run = []
                continue
            stats["paragraphs"] += 1
            sid = _style_id_of(el, idx.default_paragraph_id)
            style_used.add(sid)
            if _has_content(el):
                _empty_run_report(empty_run, body, project, c)
                empty_run = []
            else:
                empty_run.append(el)
            _check_paragraph(el, sid, idx, project, c, body)
            if idx.in_group(sid, *HEADING_GROUPS) or idx.is_any(sid, *HEADING_KEYS):
                stats["headings"].append(_text_of(el))
            _caption_adjacency(blocks, j, sid, idx, project, c, body)
        _empty_run_report(empty_run, body, project, c)
    stats["styles_used"] = style_used

    # 未映射的样式：产物里的段落样式 → w:name，再和 profile [styles] 的值（不区分大小写）比。
    # 不维护硬编码白名单——渲染器用到的每个段落样式都应由 profile [styles] 命名，否则就是漂移。
    # 只排除文档的默认段落样式（没写 pStyle 的段落落在它上）。
    unmapped = []
    for sid_ in sorted(style_used):
        if not sid_ or sid_ == idx.default_paragraph_id or sid_ not in idx.paragraph_ids:
            continue
        if idx.name_of.get(sid_, sid_).lower() not in idx.mapped_names:
            unmapped.append((idx.name(sid_), sid_))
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
        st = idx.element_of.get(sid)
        rpr = st.find(qn("w:rPr")) if st is not None else None
        fonts = rpr.find(qn("w:rFonts")) if rpr is not None else None
        if (
            fonts is not None
            and fonts.get(qn("w:eastAsia")) is None
            and fonts.get(qn("w:eastAsiaTheme")) is None
        ):
            _add(
                c,
                project,
                "DOCX/EASTASIA-FONT",
                f"样式 {idx.name(sid)!r} 未显式设置 eastAsia 字体",
                suggestion=f"在模板规格 {_spec_name(project)} 的 [[styles]] 为该样式设 eastAsia",
                loc=_style_loc(sid),
            )

    # 4. 表格（含嵌套）：三线表边框、重复表头
    _tables(body, project, c, stats)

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
            loc=_doc_loc("//m:oMath"),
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
            loc=_doc_loc("//a:blip[@r:id]"),
        )
    n_svg = document_xml.count("svgBlip")
    if n_svg != n_svg_src:
        _add(
            c,
            project,
            "DOCX/IMAGE-EMBEDDED",
            f"原生 SVG 数 {n_svg}，源稿 SVG 图 {n_svg_src}",
            expected="相等",
            loc=_doc_loc("//asvg:svgBlip"),
        )
    media = [n for n in z.namelist() if n.startswith("word/media/")]
    if n_svg_src and not any(n.endswith(".svg") for n in media):
        _add(
            c,
            project,
            "DOCX/IMAGE-EMBEDDED",
            "源稿有 SVG 但 word/media 没有 .svg 部件",
            loc=_doc_loc(part="word/media/"),
        )

    # 7. 目录域、页码域
    if "TOC \\o" not in document_xml and "TOC \\h" not in document_xml:
        _add(
            c,
            project,
            "DOCX/TOC-FIELD",
            "产物没有 TOC 域（目录是手敲的或缺失）",
            loc=_doc_loc(TOC_XPATH),
        )
    elif "按 F9" in document_xml:
        # 渲染器有意保留占位：不把 Word 刷新后的域写回（Word SaveAs 会重写样式表，见 backend.py）。
        # Word 打开后 F9 即刷新；这是设计，不是缺陷——只记 info 提醒交付前刷新。
        _add(
            c,
            project,
            "DOCX/TOC-FIELD",
            f"目录域为占位，Word 打开后按 F9 刷新（{pdf_note}）",
            suggestion=toc_suggestion,
            loc=_doc_loc(TOC_XPATH),
        )
        for d_ in reversed(c.items):
            if d_.rule_id == "DOCX/TOC-FIELD" and "占位" in d_.message:
                d_.severity = Severity.INFO
                break
    footers = [n for n in z.namelist() if re.match(r"word/footer\d*\.xml", n)]
    page_xpath = '//w:instrText[contains(., "PAGE")]'
    if not any("PAGE" in z.read(n).decode("utf-8") for n in footers):
        _add(
            c,
            project,
            "DOCX/PAGE-FIELD",
            "页脚没有 PAGE 域",
            loc=_doc_loc(page_xpath, part=footers[0] if footers else "word/footer1.xml"),
        )

    # 8. 页面设置 = 模板规格（取 profile [layout.page]）
    _page_setup(document_xml, project, c)

    # 9. 外部关系：只允许 http(s) 超链接
    _external_links(z, project, c)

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
            loc=_doc_loc("//w:ins | //w:del | //w:commentRangeStart"),
        )

    # 11. 节的页码格式 / 重启 = 角色设定
    _section_numbering(d, project, c)
    return {**stats, "styles_used": sorted(style_used)}


def _check_paragraph(p, sid: str, idx: StyleIndex, project, c: Collector, body) -> None:
    text = _text_of(p)
    runs = _runs_of(p)

    def where() -> Location:
        return _doc_loc(_xpath(p, body))

    # 软回车：正文/列表/题注样式里出现 w:br（非 page）就是拿软回车垫行
    brs = [
        b
        for r in runs
        for b in r.findall(qn("w:br"))
        if b.get(qn("w:type")) not in ("page", "column")
    ]
    br_ok = idx.is_any(sid, *SOFT_RETURN_OK_KEYS) or idx.in_group(sid, *SOFT_RETURN_OK_GROUPS)
    if brs and text.strip() and not br_ok:
        _add(
            c,
            project,
            "DOCX/SOFT-RETURN",
            f"段落含 {len(brs)} 个软回车（w:br）：{text[:30]!r}",
            suggestion="拆成两段，或用列表",
            loc=where(),
        )
    # 直接格式：字符/段落属性应一律经样式（ADR 004 §）；只允许几何量
    # 例外：引用上标（citation 字符样式）与行内代码（CodeChar 字符样式）是语义性的，不算漂移
    if idx.is_any(sid, *DIRECT_FORMAT_KEYS) or idx.in_group(sid, *DIRECT_FORMAT_GROUPS):
        for r in runs:
            rpr = r.find(qn("w:rPr"))
            if rpr is None:
                continue
            if any(
                rpr.find(qn(t)) is not None
                for t in ("w:sz", "w:b", "w:i", "w:rFonts", "w:u", "w:color")
            ):
                _add(
                    c,
                    project,
                    "DOCX/DIRECT-FORMAT",
                    f"样式 {idx.name(sid)!r} 的段落里有 run 带直接字符格式：{_text_of(r)[:30]!r}",
                    expected="格式经样式施加（ADR 004）",
                    loc=where(),
                )
                break
    # 上下标：w:vertAlign 冒充**数学**上下标。带字符样式且上标来自该样式（引用 / 脚注引用）是语义性的，
    # 只报正文里裸的 vertAlign
    for r in runs:
        rpr = r.find(qn("w:rPr"))
        if rpr is None or rpr.find(qn("w:vertAlign")) is None:
            continue
        rstyle = rpr.find(qn("w:rStyle"))
        rsid = rstyle.get(qn("w:val")) if rstyle is not None else None
        if rsid and (idx.is_any(rsid, "citation") or rsid in idx.superscript_ids):
            continue
        _add(
            c,
            project,
            "DOCX/TEXT-SUBSCRIPT",
            f"用 w:vertAlign 冒充上下标：{_text_of(r)[:30]!r}（样式 {idx.name(sid)!r}）",
            expected="数学上下标用 $x_i$（OMML）；引用上标用 profile [styles] 的 citation 字符样式",
            loc=where(),
        )
        break


def _empty_run_report(empty: list, body, project, c: Collector) -> None:
    if len(empty) >= 2:
        _add(
            c,
            project,
            "DOCX/EMPTY-PARA-RUN",
            f"连续 {len(empty)} 个空段垫行",
            suggestion="用样式的段前后距控制留白，不要插空段",
            loc=_doc_loc(_xpath(empty[0], body)),
        )


def _caption_adjacency(blocks: list, j: int, sid: str, idx: StyleIndex, project, c, body) -> None:
    """图题在下、表题在上：看同一容器里紧挨着的块（段落或表格）。"""
    p = blocks[j]

    def where() -> Location:
        return _doc_loc(_xpath(p, body))

    text = _text_of(p)
    if idx.is_any(sid, "figure.caption"):
        # 上一块应是图（drawing）或图组子题；图组总题的上一块是布局表格（并排子图），也算相邻
        prev = blocks[j - 1] if j > 0 else None
        ok = False
        if prev is not None:
            if prev.tag == _TBL:
                ok = layout_table_kind(prev) == "figure-group"
            else:
                psid = _style_id_of(prev, idx.default_paragraph_id)
                ok = prev.find(".//" + qn("w:drawing")) is not None or bool(
                    idx.keys(psid).intersection(("figure", "figure.subcaption"))
                )
        if not ok:
            _add(
                c,
                project,
                "DOCX/CAPTION-ADJACENCY",
                f"图题 {text[:30]!r} 上方不是图",
                expected="图题在图正下方、相邻",
                loc=where(),
            )
    elif idx.is_any(sid, "table.caption"):
        nxt = blocks[j + 1] if j + 1 < len(blocks) else None
        if nxt is None or nxt.tag != _TBL:
            _add(
                c,
                project,
                "DOCX/CAPTION-ADJACENCY",
                f"表题 {text[:30]!r} 下方不是表格",
                expected="表题在表正上方、相邻",
                loc=where(),
            )


def _tables(body, project, c: Collector, stats: dict) -> None:
    tbl_cfg = project.profile.data.get("layout", {}).get("table", {}) or {}
    exp_top = int(tbl_cfg.get("border_top_eighth_pt", 12))
    exp_bottom = int(tbl_cfg.get("border_bottom_eighth_pt", 12))
    # 表头下线的键是 border_header_eighth_pt（渲染器读的就是它）。以前读的是 schema 里不存在的
    # border_inner_eighth_pt，profile 改了表头线宽也不生效。
    exp_inner = int(tbl_cfg.get("border_header_eighth_pt", 6))
    tables = list(body.iter(_TBL))  # 顶层与嵌套表格都在内，文档顺序
    stats["tables"] = len(tables)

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

    for ti, tbl in enumerate(tables, 1):
        if layout_table_kind(tbl) is not None:
            continue  # 布局表格（图组并排）：不是内容表格，不查三线表 / 表头
        tloc = _doc_loc(_xpath(tbl, body))
        rows = tbl.findall(qn("w:tr"))
        if not rows:
            continue

        # 三线表的真实线宽在**单元格**边框（tcBorders）上：首行单元格的 top = 顶线，首行单元格的 bottom = 表头下线，
        # 末行单元格的 bottom = 底线；表级 tblBorders 全 nil 是正常做法。竖线不应出现在任何单元格上。
        problems = []
        first_tcs = rows[0].findall(qn("w:tc"))
        last_tcs = rows[-1].findall(qn("w:tc"))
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
        for ri, row in enumerate(rows):
            if any(
                _cell_sz(tc, "left")[0] == "single" or _cell_sz(tc, "right")[0] == "single"
                for tc in row.findall(qn("w:tc"))
            ):
                problems.append(f"第 {ri + 1} 行有竖线（三线表不应有）")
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
        # 重复表头（跨页的表格要重复首行）。profile 明说 repeat_header = false 时不查。
        first_trpr = rows[0].find(qn("w:trPr"))
        if (
            len(rows) >= 2
            and tbl_cfg.get("repeat_header", True)
            and (first_trpr is None or first_trpr.find(qn("w:tblHeader")) is None)
        ):
            _add(
                c,
                project,
                "DOCX/TABLE-HEADER",
                f"表 {ti}：首行未设 tblHeader（跨页时不重复表头）",
                loc=tloc,
            )


def _page_setup(document_xml: str, project, c: Collector) -> None:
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
                loc=_doc_loc("//w:sectPr/w:pgSz"),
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
                loc=_doc_loc("//w:sectPr/w:pgMar"),
            )


def _external_links(z: zipfile.ZipFile, project, c: Collector) -> None:
    part = "word/_rels/document.xml.rels"
    rels = z.read(part).decode("utf-8")
    for m in re.finditer(r"<Relationship [^>]*>", rels):
        tag = m.group(0)
        if 'TargetMode="External"' not in tag:
            continue
        tgt = re.search(r'\bTarget="([^"]+)"', tag)
        if tgt and not tgt.group(1).startswith(("http://", "https://", "mailto:")):
            rid = re.search(r'\bId="([^"]+)"', tag)
            xpath = f'//rel:Relationship[@Id="{rid.group(1)}"]' if rid else None
            _add(
                c,
                project,
                "DOCX/EXTERNAL-LINK",
                f"外部关系指向非 http(s)：{tgt.group(1)[:60]!r}",
                loc=_doc_loc(xpath, part=part),
            )


# 页码格式：profile 角色的取值 → OOXML w:pgNumType/@w:fmt（渲染器用的同一张表；"none" 靠封面不显示页眉页脚实现）
_PGNUM_FMT = {
    "decimal": "decimal",
    "lowerRoman": "lowerRoman",
    "upperRoman": "upperRoman",
    "none": "decimal",
}


def _section_numbering(d, project, c: Collector) -> None:
    """每个部件对应一节；节的页码格式与重启必须等于角色设定。

    部件 → 节的对应与渲染器一致：第一个部件用第 1 节，之后每个 section = "new" 的角色新开一节。
    节数对不上就只报一条（没法逐节对齐）；角色设定取**生效**的角色（profile ← 项目 [roles]）。
    """
    roles = getattr(project, "roles", None) or project.profile.data.get("roles", {})
    per_part = []  # (part, role, 节序号 0 起)
    sec = 0
    for k, part in enumerate(project.manifest.parts):
        role = roles.get(part.role) or {}
        if k > 0 and role.get("section", "new") == "new":
            sec += 1
        per_part.append((part, role, sec))
    sections = list(d.sections)
    if len(sections) != sec + 1:
        _add(
            c,
            project,
            "DOCX/SECTION-NUMBERING",
            f"产物有 {len(sections)} 节，按角色的 section 设定应为 {sec + 1} 节",
            expected=f"{sec + 1} 节",
            loc=_doc_loc("//w:sectPr"),
        )
        return
    for part, role, si in per_part:
        pn = role.get("page_numbering")
        if not pn:
            continue  # 角色没设：沿用上一节（渲染器不动它）
        want_fmt = _PGNUM_FMT.get(pn, pn)
        want_start = "1" if role.get("restart_numbering") else None
        el = sections[si]._sectPr.find(qn("w:pgNumType"))
        got_fmt = el.get(qn("w:fmt")) if el is not None else None
        got_start = el.get(qn("w:start")) if el is not None else None
        if got_fmt != want_fmt or got_start != want_start:
            got = f"fmt={got_fmt!r}" + (f", start={got_start!r}" if got_start else "")
            want = f"fmt={want_fmt!r}" + (", start=1" if want_start else "")
            who = part.id or part.role
            _add(
                c,
                project,
                "DOCX/SECTION-NUMBERING",
                f"第 {si + 1} 节（部件 {who}，角色 {part.role}）页码 {got or '未设置'}，"
                f"角色设定 {want}",
                expected=want,
                loc=_doc_loc(f"(//w:sectPr)[{si + 1}]/w:pgNumType"),
            )


def heading_texts(docx_path: Path, project) -> list[str]:
    """产物里标题段落的文字（按 profile [styles] 的 heading.N / part.heading 认），版面级孤标题检查用。"""
    import docx

    d = docx.Document(str(docx_path))
    idx = _style_index(d, project)
    out = []
    for p in d.element.body.iter(_P):
        sid = _style_id_of(p, idx.default_paragraph_id)
        if idx.in_group(sid, *HEADING_GROUPS) or idx.is_any(sid, *HEADING_KEYS):
            out.append(_text_of(p))
    return out


# ---------------- PDF 级 ----------------


def verify_pdf(
    pdf: Path,
    project,
    c: Collector,
    *,
    backend: str,
    headings: list[str] | tuple[str, ...] = (),
    body_margins_pt: tuple[float, float] | None = None,
) -> dict:
    """对已知后端导出的 PDF 做版面检查。需要 pypdfium2（pdf extra）。

    ``headings``：产物里标题段落的文字（verify_docx 的返回值或 heading_texts()）。
    ``body_margins_pt``：（上、下）页边距，磅——用来把页眉页脚排除在"正文行"之外；不给就全算正文。
    返回值里 ``fonts_unreadable`` 是读不到字体的文字对象数（> 0 说明字体检查没跑全，调用方要如实标注）。
    """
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
    # 孤标题：标题文字是本页**正文**的最后一行（页眉页脚不算——页眉常是章标题，不排除会页页误报）
    heading_keys = {_squash(h) for h in headings if h and h.strip()}
    orphan = []
    for i in range(n - 1):
        lines = _page_lines(doc[i], body_margins_pt)
        last = lines[-1] if lines else ""
        if any(_is_heading_line(last, h) for h in heading_keys):
            orphan.append((i + 1, last.strip()))
    for pg, text in orphan:
        _add(
            c,
            project,
            "PDF/ORPHAN-HEADING",
            f"孤标题：{text[:30]!r} 在第 {pg} 页末尾，正文在下一页",
            suggestion="标题样式设 keepNext",
            loc=_pdf_loc(pg),
        )
    # 字体：列出真正画了字的文字对象的字体，与期望集合比对。一条诊断一个位置：每种字体一条，
    # 位置是它首次出现的页。
    used: dict[str, int] = {}
    unreadable = 0
    for i in range(n):
        page = doc[i]
        tp = page.get_textpage()
        for obj in page.get_objects(textpage=tp):
            if obj.type != pdfium.raw.FPDF_PAGEOBJ_TEXT:
                continue
            # 读不出文字就按"有字"处理：宁可多查一个对象，不要漏掉一种字体
            try:
                text = obj.extract()
            except Exception:
                text = " "
            if not text.strip():
                continue  # 空白 / 制表符对象没有可见字形：Word 会给它们随便挂一个字体，不算数
            name = _font_base_name(obj)
            if not name:
                unreadable += 1
                continue
            used.setdefault(name, i + 1)
    expected_keys, expected_names, judged = _expected_fonts(project)
    if judged:
        for name, pg in sorted(used.items()):
            if not _font_expected(name, expected_keys):
                _add(
                    c,
                    project,
                    "PDF/FONT-UNEXPECTED",
                    f"PDF 用了期望集合之外的字体 {name!r}（首见第 {pg} 页）",
                    expected="模板 / profile 声明的字体之一：" + "、".join(sorted(expected_names)),
                    suggestion="缺字体时渲染器会回退：安装字体，或在 profile 的 "
                    '[rules."PDF/FONT-UNEXPECTED".params] extra_fonts 里登记',
                    loc=_pdf_loc(pg),
                )
    return {
        "pages": n,
        "fonts": sorted(used),
        "fonts_unreadable": unreadable,
        "fonts_judged": judged,
    }


def _page_lines(page, margins: tuple[float, float] | None) -> list[str]:
    """页面上的文字行，自上而下。给了（上、下）页边距就只取版心带内的行。"""
    tp = page.get_textpage()
    _, page_h = page.get_size()
    segs = []
    for i in range(tp.count_rects()):
        left, bottom, right, top = tp.get_rect(i)
        if margins is not None:
            top_pt, bottom_pt = margins
            if page_h - top < top_pt - _BAND_TOL_PT:  # 在上页边距里：页眉
                continue
            if page_h - bottom > page_h - bottom_pt + _BAND_TOL_PT:  # 在下页边距里：页脚
                continue
        segs.append((bottom, left, right, top))
    segs.sort(key=lambda s: (-s[0], s[1]))
    lines: list[tuple[float, list]] = []
    for seg in segs:
        if lines and abs(lines[-1][0] - seg[0]) <= _LINE_TOL_PT:
            lines[-1][1].append(seg)
        else:
            lines.append((seg[0], [seg]))
    out = []
    for _b, parts in lines:
        left = min(p[1] for p in parts)
        right = max(p[2] for p in parts)
        bottom = min(p[0] for p in parts)
        top = max(p[3] for p in parts)
        out.append(tp.get_text_bounded(left, bottom, right, top))
    return out


def _squash(s: str) -> str:
    return "".join(s.split()).casefold()


def _is_heading_line(line: str, heading_key: str) -> bool:
    """这一行是不是那个标题：整行相等；或标题太长折了行、这是它的第一行（要够长，避免把以标题开头的正文当标题）。"""
    key = _squash(line)
    if not key:
        return False
    return key == heading_key or (
        len(key) >= 4 and len(key) * 10 >= len(heading_key) * 6 and heading_key.startswith(key)
    )


def _font_base_name(obj) -> str | None:
    """文字对象的字体基名。pypdfium2 ≥ 5.1 是 PdfTextObj.get_font()，旧版是 .font 属性；读不到返回 None。

    以前直接取 obj.font：5.1 起这个属性没了，异常被吞掉，"用到的字体"永远是空集——字体回退检查
    从此从不触发，却看起来像通过。
    """
    get_font = getattr(obj, "get_font", None)
    font = get_font() if callable(get_font) else getattr(obj, "font", None)
    if font is None:
        return None
    try:
        return font.get_base_name() or None
    except Exception:
        return None


def _font_key(name: str) -> str:
    """字体名的规范形：去掉子集前缀（ABCDEF+）、空白与连字符，小写。"BCDKEE+TimesNewRomanPSMT"
    与 "Times New Roman" 是一家：按前缀比，不按名字表认（核心包不硬编码字体名，H6）。"""
    return re.sub(r"[\s\-_]+", "", re.sub(r"^[A-Z]{6}\+", "", name)).lower()


def _font_expected(name: str, expected_keys: set[str]) -> bool:
    key = _font_key(name)
    return any(key == e or key.startswith(e) for e in expected_keys)


def _expected_fonts(project) -> tuple[set[str], set[str], bool]:
    """期望字体的（规范形集合, 原名集合, 是否有依据可判）。

    来源只有三处，没有写死的字体表（H6）：
    - 项目模板：styles.xml 的 w:rFonts，加上经主题引用的西文字体（assets.project_fonts）；
    - profile 的 [layout.math].font：公式字体由渲染器用于 OMML，不在任何样式的 rFonts 里；
    - 规则参数 extra_fonts：profile 或项目覆盖都可给——中文名字体在 PDF 里是英文名（宋体 → SimSun），
      模板里只写了中文名时要在这里补英文名。
    模板里一个字体都读不到（文件坏了 / 只剩 LFS 指针）就没有依据：期望集合残缺，判了全是假 error——
    不判（与 Q20 对 SVG 字体的保守做法一致）。
    """
    template_fonts = project_fonts(project, theme=True)
    names = set(template_fonts)
    math_font = (project.profile.data.get("layout", {}).get("math", {}) or {}).get("font")
    if isinstance(math_font, str) and math_font.strip():
        names.add(math_font)
    eff = (getattr(project, "rules", None) or {}).get("PDF/FONT-UNEXPECTED")
    extra = ((getattr(eff, "params", None) or {}) if eff else {}).get("extra_fonts", [])
    names.update(str(x) for x in (extra if isinstance(extra, list) else []) if str(x).strip())
    return {_font_key(x) for x in names}, names, bool(template_fonts)
