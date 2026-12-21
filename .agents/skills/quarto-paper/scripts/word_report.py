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


def prepare(src, dest, title, convert):
    doc = Document(src)
    if len(doc.sections) != 1 or doc._element.xpath(
        '//w:instrText[contains(.,"TOC ")]'
    ):
        raise ValueError("请使用单节且 toc: false 的 Quarto 原始输出")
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


def refresh(path):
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
    parser.add_argument("--header", required=True)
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
    prepare(args.source, tmp, args.header, args.legacy_captions)
    if args.word:
        refresh(tmp)
    if images(args.source) - images(tmp):
        raise ValueError("媒体内容发生变化")
    tmp.rename(out)
    if args.word:
        tmp.with_suffix(".pdf").rename(out.with_suffix(".pdf"))


if __name__ == "__main__":
    main()
