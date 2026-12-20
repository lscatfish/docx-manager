"""template.toml → 样式完备的 .docx（ADR 004）。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

from ..config.toml_io import issue_diagnostics, load_toml, read_text
from ..diagnostics import Collector
from .spec import TEMPLATE_SCHEMA

PAPER = {"A4": (210, 297), "Letter": (215.9, 279.4)}
ALIGN_MAP = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "both": WD_ALIGN_PARAGRAPH.JUSTIFY,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "distribute": WD_ALIGN_PARAGRAPH.DISTRIBUTE,
}
NUM_FMT = {
    "bullet": "bullet",
    "decimal": "decimal",
    "lowerLetter": "lowerLetter",
    "lowerRoman": "lowerRoman",
    "decimalParen": "decimal",
}
NUM_TEXT = {
    "bullet": "\u2022",
    "decimal": "%1.",
    "lowerLetter": "%1)",
    "lowerRoman": "%1.",
    "decimalParen": "%1）",
}


def load_spec(path: Path, collector: Collector) -> dict | None:
    path = Path(path).resolve()
    data = load_toml(path, collector, what="模板规格 ")
    if data is None:
        return None
    issues = TEMPLATE_SCHEMA.validate(data)
    if issues:
        collector.extend(issue_diagnostics(issues, text=read_text(path), file=str(path)))
    if collector.has_error:
        return None
    TEMPLATE_SCHEMA.apply_defaults(data)
    return data


def _sub(parent, tag: str, **attrs) -> OxmlElement:
    el = OxmlElement(tag)
    for k, v in attrs.items():
        el.set(qn(k), str(v))
    parent.append(el)
    return el


def _get_or_add(parent, tag: str) -> OxmlElement:
    el = parent.find(qn(tag))
    if el is None:
        el = OxmlElement(tag)
        parent.append(el)
    return el


def _twips_pt(pt: float) -> int:
    return round(pt * 20)


def _half_pt(pt: float) -> int:
    """OOXML w:sz / w:szCs 为半磅整数（ST_HpsMeasure）；10.5 磅 → 21。"""
    return round(pt * 2)


def _twips_mm(mm: float) -> int:
    return round(mm * 56.6929134)


def build_docx(spec: dict, out: Path) -> str:
    """按规格生成模板；返回 sha256。"""
    doc = Document()
    page = spec["page"]
    sec = doc.sections[0]
    if page["size"] in PAPER:
        w, h = PAPER[page["size"]]
    else:
        w, h = page["width_mm"], page["height_mm"]
    sec.page_width, sec.page_height = Mm(w), Mm(h)
    m = page["margin_mm"]
    sec.top_margin, sec.bottom_margin = Mm(m["top"]), Mm(m["bottom"])
    sec.left_margin, sec.right_margin = Mm(m["left"]), Mm(m["right"])
    sec.header_distance, sec.footer_distance = Mm(page["header_mm"]), Mm(page["footer_mm"])
    pgmar = sec._sectPr.pgMar
    pgmar.set(qn("w:gutter"), str(_twips_mm(page["gutter_mm"])))
    content_twips = _twips_mm(w - m["left"] - m["right"] - page["gutter_mm"])

    # ---- docDefaults ----
    d = spec["defaults"]
    styles_el = doc.styles.element
    rpr_def = styles_el.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    for child in list(rpr_def):
        rpr_def.remove(child)
    _sub(
        rpr_def,
        "w:rFonts",
        **{
            "w:ascii": d["latin"],
            "w:hAnsi": d["latin"],
            "w:eastAsia": d["east_asia"],
            "w:cs": d["latin"],
        },
    )
    _sub(rpr_def, "w:sz", **{"w:val": _half_pt(d["size_pt"])})
    _sub(rpr_def, "w:szCs", **{"w:val": _half_pt(d["size_pt"])})
    _sub(rpr_def, "w:lang", **{"w:val": d["lang"], "w:eastAsia": d["lang"], "w:bidi": "ar-SA"})

    # ---- Normal：关闭中西文自动间距，避免"没写空格却显宽" ----
    normal = doc.styles["Normal"]
    normal.font.name = d["latin"]
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), d["east_asia"])
    normal.font.size = Pt(d["size_pt"])
    ppr = normal.element.get_or_add_pPr()
    _sub(ppr, "w:autoSpaceDE", **{"w:val": "0"})
    _sub(ppr, "w:autoSpaceDN", **{"w:val": "0"})

    # ---- 编号定义 ----
    numbering_ids: dict[str, int] = {}
    for i, n in enumerate(spec.get("numbering", []), start=100):
        numbering_ids[n["id"]] = _add_numbering(doc, n, i, d)

    # ---- 样式 ----
    styles = list(spec["styles"])
    pending = styles[:]
    placed: set[str] = set()
    while pending:
        progressed = False
        for s in list(pending):
            base = s.get("based_on")
            if base and base not in placed and not _style_exists(doc, base):
                continue
            _write_style(doc, s, numbering_ids, d)
            placed.add(s["name"])
            pending.remove(s)
            progressed = True
        if not pending:
            break
        if not progressed:
            names = ", ".join(s["name"] for s in pending)
            raise ValueError(f"样式 based_on 指向不存在的样式：{names}")
    # 第二遍：next 样式（可能互相引用或自引用）
    for s in styles:
        if s.get("next") and s.get("type", "paragraph") == "paragraph":
            ppr = doc.styles[s["name"]].element.get_or_add_pPr()
            for old in ppr.findall(qn("w:next")):
                ppr.remove(old)
            _sub(ppr, "w:next", **{"w:val": doc.styles[s["next"]].style_id})

    # ---- 页眉 / 页脚（模板默认；渲染时按节克隆并替换 {{part}}）----
    _write_header(sec, spec["header"], content_twips, doc)
    _write_footer(sec, spec["footer"], doc)

    core = doc.core_properties
    core.title = spec["template"]["title"]
    core.author = "docx-manager"
    core.comments = f"docx-manager template {spec['template']['id']} {spec['template']['version']}"
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)
    return hashlib.sha256(out.read_bytes()).hexdigest()


def _style_exists(doc, name: str) -> bool:
    try:
        doc.styles[name]
    except KeyError:
        return False
    return True


def _add_numbering(doc, n: dict, idx: int, d: dict) -> int:
    numbering = doc.part.numbering_part.element
    abstract_id = idx
    abs_el = OxmlElement("w:abstractNum")
    abs_el.set(qn("w:abstractNumId"), str(abstract_id))
    abs_el.set(qn("w:multiLevelType"), "hybridMultilevel")
    for lvl in range(3):
        lvl_el = _sub(abs_el, "w:lvl", **{"w:ilvl": str(lvl)})
        _sub(lvl_el, "w:start", **{"w:val": "1"})
        _sub(lvl_el, "w:numFmt", **{"w:val": NUM_FMT[n["kind"]]})
        _sub(lvl_el, "w:lvlText", **{"w:val": NUM_TEXT[n["kind"]]})
        _sub(lvl_el, "w:lvlJc", **{"w:val": "left"})
        ppr = _sub(lvl_el, "w:pPr")
        left_chars = n["left_chars"] + lvl * n["hanging_chars"]
        _sub(
            ppr,
            "w:ind",
            **{
                "w:leftChars": str(left_chars * 100),
                "w:left": str(_twips_pt(left_chars * d["size_pt"])),
                "w:hangingChars": str(n["hanging_chars"] * 100),
                "w:hanging": str(_twips_pt(n["hanging_chars"] * d["size_pt"])),
            },
        )
        rpr = _sub(lvl_el, "w:rPr")
        _sub(
            rpr,
            "w:rFonts",
            **{"w:ascii": d["latin"], "w:hAnsi": d["latin"], "w:eastAsia": d["east_asia"]},
        )
    # abstractNum 必须位于所有 num 之前
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abs_el)
    else:
        numbering.append(abs_el)
    num_id = idx
    num_el = _sub(numbering, "w:num", **{"w:numId": str(num_id)})
    _sub(num_el, "w:abstractNumId", **{"w:val": str(abstract_id)})
    return num_id


def _write_style(doc, s: dict, numbering_ids: dict[str, int], d: dict) -> None:
    name = s["name"]
    stype = WD_STYLE_TYPE.CHARACTER if s["type"] == "character" else WD_STYLE_TYPE.PARAGRAPH
    if _style_exists(doc, name):
        st = doc.styles[name]
    else:
        st = doc.styles.add_style(name, stype)
    st.quick_style = True
    if s.get("based_on"):
        st.base_style = doc.styles[s["based_on"]]
    latin = s.get("latin", d["latin"])
    east = s.get("east_asia", d["east_asia"])
    size = s.get("size_pt", d["size_pt"])
    # 规格里写的样式一律显式写入字体/字号/粗斜/颜色，覆盖内置样式残留的主题色与斜体
    rpr = st.element.get_or_add_rPr()
    fonts = _get_or_add(rpr, "w:rFonts")
    fonts.set(qn("w:ascii"), latin)
    fonts.set(qn("w:hAnsi"), latin)
    fonts.set(qn("w:eastAsia"), east)
    fonts.set(qn("w:cs"), latin)
    _get_or_add(rpr, "w:sz").set(qn("w:val"), str(_half_pt(size)))
    _get_or_add(rpr, "w:szCs").set(qn("w:val"), str(_half_pt(size)))
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        if fonts.get(qn("w:" + attr)) is not None:
            del fonts.attrib[qn("w:" + attr)]
    st.font.bold = bool(s.get("bold", False))
    st.font.italic = bool(s.get("italic", False))
    if s.get("underline") is not None:
        st.font.underline = s["underline"]
    if s.get("superscript") is not None:
        st.font.superscript = s["superscript"]
    from docx.shared import RGBColor

    st.font.color.rgb = RGBColor.from_string((s.get("color") or "000000").upper())
    if stype == WD_STYLE_TYPE.CHARACTER:
        return
    pf = st.paragraph_format
    # 清掉内置样式（如 Header/Footer）自带的制表位，避免与段落级制表位冲突
    ppr0 = st.element.get_or_add_pPr()
    tabs = ppr0.find(qn("w:tabs"))
    if tabs is not None:
        ppr0.remove(tabs)
    if s.get("align"):
        pf.alignment = ALIGN_MAP[s["align"]]
    if s.get("line_pt"):
        if s.get("line_rule", "exact") == "exact":
            pf.line_spacing = Pt(s["line_pt"])
        else:
            sp = _get_or_add(st.element.get_or_add_pPr(), "w:spacing")
            sp.set(qn("w:line"), str(_twips_pt(s["line_pt"])))
            sp.set(qn("w:lineRule"), s["line_rule"])
    elif s.get("line_multiple"):
        pf.line_spacing = s["line_multiple"] / 100
    pf.space_before = Pt(s.get("space_before_pt", 0))
    pf.space_after = Pt(s.get("space_after_pt", 0))
    ppr = st.element.get_or_add_pPr()
    ind = ppr.find(qn("w:ind"))
    if ind is not None:
        ppr.remove(ind)
    ind_attrs = {}
    if s.get("first_line_chars"):
        ind_attrs["w:firstLineChars"] = str(s["first_line_chars"] * 100)
        ind_attrs["w:firstLine"] = str(_twips_pt(s["first_line_chars"] * size))
    elif s.get("first_line_pt") is not None:
        ind_attrs["w:firstLine"] = str(_twips_pt(s["first_line_pt"]))
    if s.get("left_chars"):
        ind_attrs["w:leftChars"] = str(s["left_chars"] * 100)
        ind_attrs["w:left"] = str(_twips_pt(s["left_chars"] * size))
    if s.get("right_chars"):
        ind_attrs["w:rightChars"] = str(s["right_chars"] * 100)
        ind_attrs["w:right"] = str(_twips_pt(s["right_chars"] * size))
    if ind_attrs:
        # w:ind 必须位于 w:spacing 之后、w:jc 之前等顺序：用 get_or_add_ind 保持 schema 顺序
        ind_el = ppr.get_or_add_ind()
        for k, v in ind_attrs.items():
            ind_el.set(qn(k), v)
    if s.get("keep_with_next") is not None:
        pf.keep_with_next = s["keep_with_next"]
    if s.get("keep_together") is not None or s.get("keep_lines") is not None:
        pf.keep_together = s.get("keep_together", s.get("keep_lines"))
    if s.get("outline_level") is not None:
        ol = ppr.find(qn("w:outlineLvl"))
        if ol is None:
            ol = OxmlElement("w:outlineLvl")
            ppr.append(ol)
        ol.set(qn("w:val"), str(s["outline_level"]))
    if s.get("shading"):
        shd = ppr.find(qn("w:shd"))
        if shd is None:
            shd = OxmlElement("w:shd")
            ppr.append(shd)
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), s["shading"].upper())
    if s.get("bottom_border_eighth_pt"):
        pbdr = OxmlElement("w:pBdr")
        _sub(
            pbdr,
            "w:bottom",
            **{
                "w:val": "single",
                "w:sz": str(s["bottom_border_eighth_pt"]),
                "w:space": "1",
                "w:color": "auto",
            },
        )
        ppr.insert(0, pbdr)
    nid = s.get("numbering")
    if nid:
        numid = numbering_ids[nid]
        numpr = ppr.find(qn("w:numPr"))
        if numpr is None:
            numpr = OxmlElement("w:numPr")
            ppr.insert(0, numpr)
        _sub(numpr, "w:ilvl", **{"w:val": "0"})
        _sub(numpr, "w:numId", **{"w:val": str(numid)})


def _field(paragraph, instr: str, placeholder: str = "1") -> None:
    r = paragraph.add_run()
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "begin")
    r._r.append(fc)
    r2 = paragraph.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r2._r.append(it)
    r3 = paragraph.add_run()
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    r3._r.append(sep)
    paragraph.add_run(placeholder)
    r5 = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    r5._r.append(end)


def _write_header(sec, h: dict, content_twips: int, doc) -> None:
    hdr = sec.header
    hdr.is_linked_to_previous = False
    p = hdr.paragraphs[0]
    p.style = doc.styles[h["style"]]

    def _text_with_fields(text: str) -> None:
        """{{page}} → PAGE 域；其余按字面。{{part}} / {{chapter}} 留给渲染时替换成文字。

        曾把 {{chapter}} 写成 STYLEREF "Heading 1" 域：中文 Word 里内置样式的显示名是"标题 1"，
        域代码里的样式名要和运行时的本地化名一致——英文写法在中文 Word 全页报"应用 Heading 1"，
        写中文在英文 Word 又不行。不可移植，改为渲染时写文字（每个一级标题开新节）。
        """
        tokens = re.split(r"(\{\{page\}\})", text)
        for tok in tokens:
            if tok == "{{page}}":
                _field(p, "PAGE")
            elif tok:
                p.add_run(tok)

    # 顺序敏感：左文字 → 右制表符 → 右文字（曾把 left 挪到 right 之后，页眉变成 "\t 右 左"）
    if h.get("left"):
        _text_with_fields(h["left"])
    if h.get("right"):
        ppr = p._p.get_or_add_pPr()
        tabs = ppr.get_or_add_tabs()
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls

        tabs.append(parse_xml(f'<w:tab {nsdecls("w")} w:val="right" w:pos="{content_twips}"/>'))
        p.add_run("\t")
        _text_with_fields(h["right"])
    if h.get("border_bottom_eighth_pt"):
        pbdr = OxmlElement("w:pBdr")
        _sub(
            pbdr,
            "w:bottom",
            **{
                "w:val": "single",
                "w:sz": str(h["border_bottom_eighth_pt"]),
                "w:space": "1",
                "w:color": "auto",
            },
        )
        p._p.get_or_add_pPr().insert(0, pbdr)


def _write_footer(sec, f: dict, doc) -> None:
    ftr = sec.footer
    ftr.is_linked_to_previous = False
    p = ftr.paragraphs[0]
    p.style = doc.styles[f["style"]]
    if f.get("align"):
        p.paragraph_format.alignment = ALIGN_MAP[f["align"]]
    text = f.get("text", "{{page}}")
    parts = text.split("{{page}}")
    for i, part in enumerate(parts):
        if part:
            p.add_run(part)
        if i < len(parts) - 1:
            _field(p, "PAGE")
