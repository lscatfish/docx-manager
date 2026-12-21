import sys
from pathlib import Path

import pytest
from docx import Document

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / ".agents/skills/quarto-paper/scripts")
)
from word_report import prepare


def example(path, reference="图1.3"):
    doc = Document()
    doc.add_paragraph("测试稿", "Title")
    doc.add_heading("摘要", 1)
    doc.add_paragraph("示例")
    doc.add_heading("第一章", 1)
    doc.add_paragraph(f"见{reference}与图1.1。")
    for label in ["图1.1", "图1.3"]:
        doc.add_paragraph("图像位置")
        p = doc.add_paragraph(label, style="Caption")
        p.add_run(" 示例")
    doc.save(path)


def test_word_report(tmp_path: Path):
    src = tmp_path / "input.docx"
    out = tmp_path / "report.docx"
    example(src)
    prepare(src, out, "测试页眉", True)
    doc = Document(out)
    cover, front, body = doc.sections
    assert not cover.footer.paragraphs[0].text
    for section, fmt in [(front, "upperRoman"), (body, "decimal")]:
        assert section._sectPr.xpath("./w:pgNumType/@w:fmt") == [fmt]
        assert section._sectPr.xpath("./w:pgNumType/@w:start") == ["1"]
        assert section.footer._element.xpath("//w:instrText/text()") == [" PAGE "]
    assert body.header._element.xpath("//w:instrText/text()") == [" STYLEREF 1 "]
    codes = doc._element.xpath("//w:instrText/text()")
    assert sum("TOC " in c for c in codes) == 1
    assert codes.count(" SEQ Fig1 ") == 2
    assert [c.split()[1] for c in codes if " REF " in c] == ["Q_Fig1_3", "Q_Fig1_1"]
    assert "见图1-2与图1-1。" in [p.text for p in doc.paragraphs]
    assert "见图1.3与图1.1。" in [p.text for p in Document(src).paragraphs]


def test_missing_caption(tmp_path: Path):
    src = tmp_path / "bad.docx"
    out = tmp_path / "report.docx"
    example(src, "表2.2")
    with pytest.raises(ValueError, match="缺失题注"):
        prepare(src, out, "测试页眉", True)
    assert not out.exists()
