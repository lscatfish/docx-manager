"""OOXML 直写辅助：域代码、书签、表格边框、原生 SVG、分节。python-docx 没覆盖的部分都在这里。"""

from __future__ import annotations

import io

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Length
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml import etree

ASVG_NS = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


# ---------------- 通用元素 ----------------


def el(tag: str, **attrs) -> OxmlElement:
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(k), str(v))
    return e


def get_or_add(parent: OxmlElement, tag: str) -> OxmlElement:
    child = parent.find(qn(tag))
    if child is None:
        child = OxmlElement(tag)
        parent.append(child)
    return child


def remove_children(parent: OxmlElement, tag: str) -> None:
    for c in parent.findall(qn(tag)):
        parent.remove(c)


# ---------------- 域代码（REF / PAGE / TOC / NUMPAGES） ----------------


def add_field(paragraph: Paragraph, instr: str, *, display: str = "", dirty: bool = True) -> Run:
    """插入 ``fldChar begin / instrText / separate / display / fldChar end``。Word 打开后可 F9 更新。"""
    r1 = paragraph.add_run()
    fc = el("w:fldChar", **{"w:fldCharType": "begin"})
    if dirty:
        fc.set(qn("w:dirty"), "true")
    r1._r.append(fc)
    r2 = paragraph.add_run()
    it = el("w:instrText")
    it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    it.text = f" {instr} "
    r2._r.append(it)
    r3 = paragraph.add_run()
    r3._r.append(el("w:fldChar", **{"w:fldCharType": "separate"}))
    r4 = paragraph.add_run(display)
    r5 = paragraph.add_run()
    r5._r.append(el("w:fldChar", **{"w:fldCharType": "end"}))
    return r4


def add_bookmark(paragraph: Paragraph, name: str, bid: int) -> None:
    """书签名只能含字母数字下划线（≤40 字符）；调用方负责把 ID 规范化。"""
    start = el("w:bookmarkStart", **{"w:id": bid, "w:name": name})
    end = el("w:bookmarkEnd", **{"w:id": bid})
    # 书签包住整段内容：start 放段首、end 放段尾
    p = paragraph._p
    pPr = p.find(qn("w:pPr"))
    if pPr is not None:
        pPr.addnext(start)
    else:
        p.insert(0, start)
    p.append(end)


def add_page_break_before(paragraph: Paragraph) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    get_or_add(pPr, "w:pageBreakBefore")


def run_preserve_space(run: Run, text: str) -> Run:
    """写入带 ``xml:space="preserve"`` 的文本：标题编号后的分隔空格不能被 Word 的 TOC 域吞掉。"""
    t = el("w:t")
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    run._r.append(t)
    return run


# ---------------- 表格 ----------------


def set_cell_borders(cell, *, top=None, bottom=None, left=None, right=None) -> None:
    """每条边：None 不动；int = 八分之一磅；0 = 无边框。"""
    tcPr = cell._tc.get_or_add_tcPr()
    borders = get_or_add(tcPr, "w:tcBorders")
    for side, sz in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        if sz is None:
            continue
        existing = borders.find(qn(f"w:{side}"))
        if existing is not None:
            borders.remove(existing)
        if sz == 0:
            borders.append(el(f"w:{side}", **{"w:val": "nil"}))
        else:
            borders.append(
                el(
                    f"w:{side}",
                    **{"w:val": "single", "w:sz": int(sz), "w:space": 0, "w:color": "000000"},
                )
            )


def set_table_borders_none(table: Table) -> None:
    tblPr = table._tbl.tblPr
    remove_children(tblPr, "w:tblBorders")
    b = el("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b.append(el(f"w:{side}", **{"w:val": "nil"}))
    tblPr.append(b)


def set_repeat_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    get_or_add(trPr, "w:tblHeader")


def set_cant_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    get_or_add(trPr, "w:cantSplit")


def set_cell_width(cell, width: Length) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcW = get_or_add(tcPr, "w:tcW")
    tcW.set(qn("w:w"), str(int(width.twips)))
    tcW.set(qn("w:type"), "dxa")


def set_cell_margins(
    table: Table, *, top_pt: float, bottom_pt: float, left_pt: float, right_pt: float
) -> None:
    tblPr = table._tbl.tblPr
    remove_children(tblPr, "w:tblCellMar")
    m = el("w:tblCellMar")
    for side, pt in (
        ("top", top_pt),
        ("left", left_pt),
        ("bottom", bottom_pt),
        ("right", right_pt),
    ):
        m.append(el(f"w:{side}", **{"w:w": round(pt * 20), "w:type": "dxa"}))
    tblPr.append(m)


def set_table_layout_fixed(table: Table, total_width: Length) -> None:
    tblPr = table._tbl.tblPr
    remove_children(tblPr, "w:tblLayout")
    tblPr.append(el("w:tblLayout", **{"w:type": "fixed"}))
    remove_children(tblPr, "w:tblW")
    tblPr.append(el("w:tblW", **{"w:w": int(total_width.twips), "w:type": "dxa"}))


LAYOUT_TABLE_KINDS = ("figure-group",)


def mark_layout_table(table: Table, kind: str) -> None:
    """给布局表格打标记（w:tblCaption = "docxmgr:<kind>"）：它不是内容表格——图组用它做并排。

    verify 按标记跳过三线表 / 表头检查，图题紧随其后也算相邻；Word 的"表格标题"属性对读者不可见。
    """
    if kind not in LAYOUT_TABLE_KINDS:
        raise ValueError(f"未知的布局表格类型 {kind!r}")
    tblPr = table._tbl.tblPr
    remove_children(tblPr, "w:tblCaption")
    tblPr.append(el("w:tblCaption", **{"w:val": f"docxmgr:{kind}"}))


def layout_table_kind(table_or_tbl) -> str | None:
    """布局表格的类型标记；不是布局表格返回 None。接受 python-docx Table 或 <w:tbl> 元素。"""
    tbl = table_or_tbl._tbl if hasattr(table_or_tbl, "_tbl") else table_or_tbl
    tblPr = tbl.find(qn("w:tblPr"))
    if tblPr is None:
        return None
    cap = tblPr.find(qn("w:tblCaption"))
    if cap is None:
        return None
    v = cap.get(qn("w:val")) or ""
    return v.removeprefix("docxmgr:") if v.startswith("docxmgr:") else None


def set_row_height(row, height: Length, *, exact: bool = False) -> None:
    trPr = row._tr.get_or_add_trPr()
    remove_children(trPr, "w:trHeight")
    trPr.append(
        el("w:trHeight", **{"w:val": int(height.twips), "w:hRule": "exact" if exact else "atLeast"})
    )


# ---------------- 图片与原生 SVG ----------------


def _add_svg_part(doc_part, svg_bytes: bytes) -> tuple[object, str]:
    """python-docx 的 ImageParts 只认栅格格式（SVG 会 UnrecognizedImageError），
    所以用裸 Part 登记并手写 content-type；同一 sha1 的 SVG 复用同一 part。"""
    import hashlib

    from docx.opc.packuri import PackURI
    from docx.opc.part import Part

    pkg = doc_part.package
    digest = hashlib.sha1(svg_bytes).hexdigest()
    attr = "_docxmgr_svg_parts"
    cache = getattr(pkg, attr, None)
    if cache is None:
        cache = {}
        setattr(pkg, attr, cache)
    if digest in cache:
        svg_part = cache[digest]
    else:
        names = {p.partname for p in pkg.iter_parts()}
        i = 1
        while PackURI(f"/word/media/image{i}.svg") in names:
            i += 1
        svg_part = Part(PackURI(f"/word/media/image{i}.svg"), "image/svg+xml", svg_bytes, pkg)
        cache[digest] = svg_part
    return svg_part, doc_part.relate_to(
        svg_part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
    )


def svg_blip_run(
    run: Run,
    png_stream: io.BytesIO,
    svg_bytes: bytes,
    *,
    width: Length | None = None,
    height: Length | None = None,
    doc_part=None,
):
    """先插 PNG（后备），再把 SVG 作为 ``asvg:svgBlip`` 挂到同一个 ``a:blip`` 上。Word 2016+ 渲染为矢量。"""
    inline = run.add_picture(png_stream, width=width, height=height)
    if doc_part is None:
        return inline
    _svg_part, rId = _add_svg_part(doc_part, svg_bytes)
    blip = inline._inline.graphic.graphicData.pic.blipFill.blip
    ext = el("a:extLst")
    e = etree.SubElement(ext, qn("a:ext"))
    e.set("uri", "{96DAC541-7B7A-43D3-8B79-37D633B846F1}")
    # lxml SubElement 用 Clark 记法会自动生成 ns0 前缀；Word 接受任意前缀，但为可读性用 asvg
    svg_blip = etree.SubElement(e, f"{{{ASVG_NS}}}svgBlip", nsmap={"asvg": ASVG_NS})
    svg_blip.set(qn("r:embed"), rId)
    blip.append(ext)
    return inline


def set_picture_descr(inline, descr: str, title: str = "") -> None:
    """无障碍/替代文本：wp:docPr 的 descr/title。"""
    docPr = inline._inline.extent.getparent().find(qn("wp:docPr"))
    if docPr is None:
        docPr = (
            inline._inline.xpath("./wp:docPr")[0] if inline._inline.xpath("./wp:docPr") else None
        )
    if docPr is not None:
        docPr.set("descr", descr[:250])
        if title:
            docPr.set("title", title[:250])


# ---------------- 节与页码 ----------------


def set_page_number_format(section, fmt: str = "decimal", *, start: int | None = None) -> None:
    sectPr = section._sectPr
    remove_children(sectPr, "w:pgNumType")
    attrs = {"w:fmt": fmt}
    if start is not None:
        attrs["w:start"] = start
    sectPr.append(el("w:pgNumType", **attrs))


def set_header_footer_link(section, *, header: bool = False, footer: bool = False) -> None:
    if header:
        section.header.is_linked_to_previous = header
    if footer:
        section.footer.is_linked_to_previous = footer


def keep_with_next(paragraph: Paragraph) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    get_or_add(pPr, "w:keepNext")


def keep_lines(paragraph: Paragraph) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    get_or_add(pPr, "w:keepLines")


def set_outline_level(paragraph: Paragraph, level: int) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    remove_children(pPr, "w:outlineLvl")
    pPr.append(el("w:outlineLvl", **{"w:val": level}))


def set_style_outline_level(style, level: int) -> None:
    pPr = style.element.get_or_add_pPr()
    remove_children(pPr, "w:outlineLvl")
    pPr.append(el("w:outlineLvl", **{"w:val": level}))


def set_run_font_east_asia(run: Run, name: str) -> None:
    rPr = run._r.get_or_add_rPr()
    rFonts = get_or_add(rPr, "w:rFonts")
    rFonts.set(qn("w:eastAsia"), name)


def set_run_no_proof(run: Run) -> None:
    rPr = run._r.get_or_add_rPr()
    get_or_add(rPr, "w:noProof")


def add_tab_stop_right_at(paragraph: Paragraph, pos: Length) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    tabs = get_or_add(pPr, "w:tabs")
    tabs.append(el("w:tab", **{"w:val": "right", "w:pos": int(pos.twips)}))


def add_tab_stop_center_at(paragraph: Paragraph, pos: Length) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    tabs = get_or_add(pPr, "w:tabs")
    tabs.append(el("w:tab", **{"w:val": "center", "w:pos": int(pos.twips)}))


def set_vertical_alignment(cell, val: str = "center") -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    remove_children(tcPr, "w:vAlign")
    tcPr.append(el("w:vAlign", **{"w:val": val}))


def set_shading(cell_or_par, fill: str) -> None:
    pr = (
        cell_or_par._tc.get_or_add_tcPr()
        if hasattr(cell_or_par, "_tc")
        else cell_or_par._p.get_or_add_pPr()
    )
    remove_children(pr, "w:shd")
    pr.append(el("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": fill}))


def emu(mm: float) -> Length:
    return Emu(round(mm * 36000))
