# /// script
# requires-python = ">=3.11"
# dependencies = ["python-docx>=1.1.2,<2", "pywin32>=310; sys_platform == 'win32'"]
# ///
"""Add Word report fields to a freshly rendered Quarto DOCX, without changing its source."""

import argparse
import hashlib
import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from docx.text.paragraph import Paragraph

NO_BREAK_SPACES = str.maketrans({"\u00a0": " ", "\u202f": " ", "\u2007": " "})

LABEL = re.compile(r"(附?[图表])([A-Z]|\d+)[.-](\d+)")


def node(tag, **attrs):
    el = OxmlElement("w:" + tag)
    for k, v in attrs.items():
        el.set(qn("w:" + k), str(v))
    return el


def field(p, code, value=""):
    p.add_run()._r.append(node("fldChar", fldCharType="begin"))
    instr = node("instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " " + code + " "
    p.add_run()._r.append(instr)
    p.add_run()._r.append(node("fldChar", fldCharType="separate"))
    p.add_run(value)
    p.add_run()._r.append(node("fldChar", fldCharType="end"))


def legacy(doc):
    """Treat original caption numbers as immutable source keys, independent of print order."""
    keys = {}
    names = set(doc._element.xpath("//w:bookmarkStart/@w:name"))
    counts = Counter()
    root = doc._element
    ident = max([0, *map(int, root.xpath("//w:bookmarkStart/@w:id"))])
    for p in doc.paragraphs:
        if p.style.style_id != "Caption":
            continue
        m = LABEL.fullmatch(p.runs[0].text) if p.runs else None
        if not m or m[0] in keys:
            raise ValueError(f"旧题注不唯一或格式错误 {p.text}")
        kind, chapter, old = m.groups()
        series = ("Fig" if kind.endswith("图") else "Tab") + chapter
        name = f"Q_{series}_{old}"
        if name in names:
            raise ValueError(f"题注书签冲突 {name}")
        names.add(name)
        counts[series] += 1
        ident += 1
        prefix = f"{kind}{chapter}-"
        keys[m[0]] = name, prefix + str(counts[series])
        start = p.runs[0]._r
        block = Paragraph(node("p"), p._parent)
        block._p.append(node("bookmarkStart", id=ident, name=name))
        block.add_run(prefix)
        field(block, "SEQ " + series, str(counts[series]))
        block._p.append(node("bookmarkEnd", id=ident))
        for child in list(block._p):
            start.addprevious(child)
        p._p.remove(start)
        table = kind.endswith("表")
        p.paragraph_format.keep_with_next = table
        other = p._p.getnext() if table else p._p.getprevious()
        if other is None:
            raise ValueError(f"题注缺少相邻对象 {p.text}")
        if table and other.tag == qn("w:tbl"):
            for para in other.xpath("./w:tr[1]/w:tc/w:p"):
                Paragraph(para, doc).paragraph_format.keep_with_next = True
        elif not table and other.tag == qn("w:p"):
            Paragraph(other, doc).paragraph_format.keep_with_next = True
    if not keys:
        raise ValueError("未找到旧稿 Caption 题注")
    refs = 0
    for t in root.xpath('//w:p[not(w:pPr/w:pStyle[@w:val="Caption"])]/w:r/w:t'):
        s = t.text or ""
        if not LABEL.search(s):
            continue
        run = t.getparent()
        if len(run.xpath("./*[not(self::w:rPr)]")) != 1:
            raise ValueError(f"无法安全拆分引用 {s}")
        block = Paragraph(node("p"), doc)

        def literal(value, block=block, run=run):
            if value:
                copy = deepcopy(run)
                copy.text = value
                block._p.append(copy)

        pos = 0
        for match in LABEL.finditer(s):
            literal(s[pos : match.start()])
            if match[0] not in keys:
                raise ValueError(f"缺失题注 {match[0]}")
            name, value = keys[match[0]]
            field(block, "REF " + name + r" \h", value)
            refs += 1
            pos = match.end()
        literal(s[pos:])
        for child in list(block._p):
            run.addprevious(child)
        run.getparent().remove(run)
    print(f"{len(keys)} captions, {refs} references")


def _set(parent, key, **attrs):
    for old in parent.findall(qn("w:" + key)):
        parent.remove(old)
    parent.append(node(key, **attrs))


def _black(props):
    _set(props, "color", val="000000")
    _set(props, "u", val="none")


def _table_font(p):
    for r in p.xpath("./w:r | ./w:hyperlink/w:r"):
        props = r.get_or_add_rPr()
        _set(
            props,
            "rFonts",
            ascii="Times New Roman",
            hAnsi="Times New Roman",
            eastAsia="宋体",
        )
        _set(props, "sz", val=21)


def _paragraph(p, alignment):
    # Quarto can emit two pPr elements for a caption. Keep just one alignment.
    props = p.get_or_add_pPr()
    for extra in p.findall(qn("w:pPr"))[1:]:
        props.extend(list(extra))
        p.remove(extra)
    _set(props, "jc", val=alignment)
    _set(props, "ind", firstLine=0)


def _label(container, caption=False):
    runs = container.xpath(".//w:t")
    text = "".join(run.text or "" for run in runs)
    match = re.match(r"^(小节|[图表式章节])[ \u00a0]*(\d+(?:[.-]\d+)*)(:[ ]*)?", text)
    if not match:
        return
    prefix, number, delimiter = match.groups()
    if prefix in {"图", "表"}:
        number = re.sub(r"^(\d+)\.(\d+)(?![.\d])", r"\1-\2", number)
    if prefix == "式" and match.end() == len(text) and not delimiter:
        number = f"（{number}）"
    replacement = (
        prefix + number + ((" " if caption else delimiter) if delimiter else "")
    )
    if replacement == match[0]:
        return
    remaining = match.end()
    for i, run in enumerate(runs):
        value = run.text or ""
        if i and not remaining:
            break
        run.text = (replacement if i == 0 else "") + value[remaining:]
        if run.text.endswith(" "):
            run.set(qn("xml:space"), "preserve")
        remaining = max(0, remaining - len(value))


def _lines(tbl):
    rows = tbl.xpath("./w:tr")
    if len(rows) < 2 or not rows[0].xpath("./w:trPr/w:tblHeader"):
        return
    # Pandoc marks the first row of image grids as a header too.
    if not "".join(rows[0].xpath("./w:tc/w:p//w:t/text()")).strip():
        return
    _set(tbl.tblPr, "jc", val="center")
    if tbl.xpath("./w:tr/w:tc/w:tcPr/w:vMerge | ./w:tr/w:tc/w:tcPr/w:gridSpan") or any(
        row.xpath("./w:trPr/w:tblHeader") for row in rows[1:]
    ):
        raise ValueError("合并单元格或多层表头需单独核对表线")
    cells = [r.xpath("./w:tc") for r in rows]
    if len({len(row) for row in cells}) != 1:
        raise ValueError("请先检查表格列数")
    values = [
        ["".join(c.xpath("./w:p//w:t/text()")).strip() for c in row] for row in cells
    ]
    total = "".join(values[-1][0].split()) in {"合计", "总计"}
    data = values[1:-1] if total else values[1:]
    long_cols = {
        j
        for j in range(len(values[0]))
        if data and sum(len(row[j]) for row in data) > 18 * len(data)
    }
    for i, row in enumerate(cells):
        for j, c in enumerate(row):
            pr = c.get_or_add_tcPr()
            for old in pr.findall(qn("w:tcBorders")):
                pr.remove(old)
            borders = node("tcBorders")
            for side, size in (
                ("top", 12 if i == 0 else 6 if total and i == len(cells) - 1 else 0),
                ("left", 0),
                ("bottom", 6 if i == 0 else 12 if i == len(cells) - 1 else 0),
                ("right", 0),
            ):
                borders.append(
                    node(side, val="single", sz=size, color="000000")
                    if size
                    else node(side, val="nil")
                )
            pr.insert_element_before(borders, "w:shd", "w:tcMar", "w:vAlign")
            for p in c.xpath("./w:p"):
                _paragraph(p, "left" if i and j in long_cols else "center")
                _table_font(p)
                if p.xpath(".//w:drawing"):
                    spacing = p.get_or_add_pPr().get_or_add_spacing()
                    spacing.set(qn("w:before"), "80")
                    spacing.set(qn("w:after"), "80")


def _tighten(p):
    """Keep mathematical objects and unit spacing intact across run splits."""
    styles = p.xpath("./w:pPr/w:pStyle/@w:val")
    if not styles or styles[0] not in {
        "BodyText",
        "FirstParagraph",
        "BlockText",
        "Dense",
        "NoteText",
        "FixedBody",
        "Compact",
    }:
        return
    if p.xpath(
        ".//w:instrText | .//w:tab | .//w:br | .//w:drawing | .//w:rStyle[@w:val='VerbatimChar']"
    ):
        return
    nodes = []
    for item in p.xpath("./w:r/w:t | ./w:hyperlink/w:r/w:t | ./m:oMath"):
        if item.tag == qn("m:oMath"):
            _tighten_text(nodes)
            nodes = []
        else:
            nodes.append(item)
    _tighten_text(nodes)


def _tighten_text(nodes):
    text = "".join(t.text or "" for t in nodes)
    spaces = set()
    for m in re.finditer(
        r"(?<=[一-鿿])[ \u00a0　]+(?=[0-9A-Za-z])|(?<=[0-9A-Za-z])[ \u00a0　]+(?=[一-鿿])",
        text,
    ):
        spaces.update(range(m.start(), m.end()))
    if not spaces:
        return
    start = 0
    for t in nodes:
        value = t.text or ""
        t.text = "".join(c for i, c in enumerate(value, start) if i not in spaces)
        start += len(value)


def layout(doc):
    for part in doc.part.package.parts:
        root = getattr(part, "element", None)
        if root is None:
            continue
        for tag in ("w:t", "m:t"):
            for text in root.iter(qn(tag)):
                if text.text:
                    text.text = text.text.translate(NO_BREAK_SPACES)
                    if text.text.startswith(" ") or text.text.endswith(" "):
                        text.set(qn("xml:space"), "preserve")
    for style in doc.styles:
        if style.style_id in {"Hyperlink", "FollowedHyperlink"}:
            _black(style.element.get_or_add_rPr())
    for p in doc._element.xpath("//w:p"):
        _tighten(p)
        for link in p.xpath("./w:hyperlink"):
            for run in link.xpath(".//w:r"):
                _black(run.get_or_add_rPr())
            _label(link)
        if p.xpath('./w:pPr/w:pStyle[@w:val="ImageCaption" or @w:val="TableCaption"]'):
            _label(p, caption=True)
            _paragraph(p, "center")
            _table_font(p)
        props = p.get_or_add_pPr()
        _set(props, "autoSpaceDN", val=0)
        _set(props, "autoSpaceDE", val=0)
    for tbl in doc._element.xpath("//w:tbl"):
        _lines(tbl)


def prepare(src, dest, title, convert):
    doc = Document(src)
    if len(doc.sections) != 1 or doc._element.xpath(
        '//w:instrText[contains(.,"TOC ")]'
    ):
        raise ValueError("请使用单节且 toc: false 的 Quarto 原始输出")
    layout(doc)
    if convert:
        legacy(doc)
    heads = [p for p in doc.paragraphs if p.style.style_id == "Heading1"]
    if heads and heads[0].text == "封面":
        cover = heads.pop(0)
        cover._p.getparent().remove(cover._p)
    front = (
        heads.pop(0)
        if heads and heads[0].text == "摘要"
        else next((p for p in doc.paragraphs if p.text.startswith("摘要")), None)
    )
    if (
        not heads
        or front is None
        or front._p not in heads[0]._p.itersiblings(preceding=True)
    ):
        raise ValueError("需要封面、摘要和至少一个正文一级标题，摘要须先于正文")
    if heads[0].text == "目录":
        raise ValueError("请先移除手工目录")
    main = heads[0]
    for boundary in [front, main]:
        sep = boundary.insert_paragraph_before()
        sep.paragraph_format.line_spacing = Pt(1)
        sep.paragraph_format.space_after = Pt(0)
        sep._p.get_or_add_pPr().append(deepcopy(doc.sections[-1]._sectPr))
        boundary.paragraph_format.page_break_before = False
    marker = main._p.getprevious()
    if front.text == "摘要":
        front.style = "Normal"
        front.alignment = 1
        for run in front.runs:
            run.bold = True
            run.font.size = Pt(16)
    heading = Paragraph(marker, doc).insert_paragraph_before("目录")
    heading.paragraph_format.page_break_before = True
    heading.alignment = 1
    heading.runs[0].bold = True
    heading.runs[0].font.size = Pt(16)
    field(Paragraph(marker, doc).insert_paragraph_before(), r'TOC \o "1-3" \h \z')
    for i, sec in enumerate(doc.sections):
        sec.header_distance = Mm(16)
        sec.footer_distance = Mm(15)
        sec.different_first_page_header_footer = False
        for hf in (sec.header, sec.footer):
            hf.is_linked_to_previous = False
        if not i:
            continue
        sec._sectPr.insert_element_before(
            node("pgNumType", fmt="upperRoman" if i == 1 else "decimal", start=1),
            "w:cols",
            "w:docGrid",
        )
        h = sec.header.paragraphs[0]
        border = node("pBdr")
        border.append(node("bottom", val="single", sz=6, space=2))
        h._p.get_or_add_pPr().append(border)
        h.paragraph_format.first_line_indent = Pt(0)
        h.paragraph_format.tab_stops.add_tab_stop(Mm(160), 2)
        h.add_run(title)
        if i == 2:
            h.add_run("\t")
            field(h, "STYLEREF 1")
        for run in h.runs:
            run.font.size = Pt(9)
        f = sec.footer.paragraphs[0]
        f.paragraph_format.first_line_indent = Pt(0)
        f.alignment = 1
        field(f, "PAGE")
    doc.save(dest)


def refresh(path, *, layout_only=False):
    import win32com.client

    word = win32com.client.DispatchEx("Word.Application")
    try:
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3
        d = word.Documents.Open(
            str(path), AddToRecentFiles=False, ConfirmConversions=False
        )
        try:
            if layout_only:
                d.Repaginate()
                d.ExportAsFixedFormat(str(path.with_suffix(".pdf")), 17)
                return
            d.Fields.Update()
            toc = d.TablesOfContents(1)
            toc.Update()
            error = d.Fields.Update()
            if error:
                raise ValueError(f"Word 域更新失败，首个错误位置 {error}")
            for _ in range(2):
                d.Repaginate()
                toc.UpdatePageNumbers()
            print(
                d.ComputeStatistics(2),
                "pages",
                d.Sections.Count,
                "sections",
                toc.Range.Paragraphs.Count,
                "TOC lines",
            )
            d.Save()
            d.ExportAsFixedFormat(str(path.with_suffix(".pdf")), 17)
        finally:
            d.Close(0)
    finally:
        word.Quit(0)


def images(path):
    with ZipFile(path) as z:
        return {
            hashlib.sha256(z.read(n)).digest()
            for n in z.namelist()
            if n.startswith("word/media/")
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--header")
    parser.add_argument(
        "--layout-only", action="store_true", help="只做中文排版，不分节或生成目录"
    )
    parser.add_argument("--legacy-captions", action="store_true")
    parser.add_argument("--word", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if (
        out.suffix.lower() != ".docx"
        or out.exists()
        or (args.word and out.with_suffix(".pdf").exists())
    ):
        parser.error("请指定新的 .docx 输出路径")
    tmp = out.with_stem(out.stem + ".building")
    if tmp.exists() or tmp.with_suffix(".pdf").exists():
        parser.error("临时输出已存在")
    if args.layout_only:
        if args.legacy_captions or args.header:
            parser.error("--layout-only 不与 --header 或 --legacy-captions 合用")
        doc = Document(args.source)
        layout(doc)
        doc.save(tmp)
    else:
        if not args.header:
            parser.error("分节交付需要 --header")
        prepare(args.source, tmp, args.header, args.legacy_captions)
    if args.word:
        refresh(tmp, layout_only=args.layout_only)
    if images(args.source) - images(tmp):
        raise ValueError("媒体内容发生变化")
    tmp.rename(out)
    if args.word:
        tmp.with_suffix(".pdf").rename(out.with_suffix(".pdf"))


if __name__ == "__main__":
    main()
