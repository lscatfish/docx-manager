"""Check actual DOCX elements independently of the layout script."""

import re
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

SKILL = Path(__file__).resolve().parents[1] / ".agents/skills/quarto-paper"
sys.path.insert(0, str(SKILL / "scripts"))
from word_report import layout, node


def assert_no_break_spaces_absent(path):
    with ZipFile(path) as z:
        for name in z.namelist():
            if name.startswith("word/") and name.endswith(".xml"):
                text = z.read(name).decode("utf-8")
                assert not re.search(
                    r"[\u00a0\u202f\u2007]|&#(?:160|8239|8199|x0*a0|x0*202f|x0*2007);",
                    text,
                    re.IGNORECASE,
                ), name


def assert_rules(tbl, total):
    rows = tbl.xpath("./w:tr")
    assert len(rows) >= 2
    for i, row in enumerate(rows):
        for cell in row.xpath("./w:tc"):
            edges = cell.xpath("./w:tcPr/w:tcBorders/*")
            assert {e.tag for e in edges} == {
                qn("w:" + key) for key in ("top", "bottom", "left", "right")
            }
            actual = {
                e.tag.split("}")[-1]: e.get(qn("w:sz"))
                for e in edges
                if e.get(qn("w:val")) != "nil"
            }
            expected = {}
            if i == 0:
                expected = {"top": "12", "bottom": "6"}
            if i == len(rows) - 1:
                expected["bottom"] = "12"
                if total:
                    expected["top"] = "6"
            assert actual == expected


def fixture(last):
    d = Document()
    t = d.add_table(rows=4, cols=2)
    t.rows[0]._tr.get_or_add_trPr().append(node("tblHeader", val="on"))
    t.cell(0, 0).text = "合计方式"
    t.cell(3, 0).text = last
    return d, t


@pytest.mark.parametrize(
    "last,total", [("普通", False), ("合计", True), ("总计", True), ("合计方式", False)]
)
def test_rules_and_mutation(last, total, tmp_path):
    d, _ = fixture(last)
    layout(d)
    f = tmp_path / "test.docx"
    d.save(f)
    table = Document(f).tables[0]._tbl
    assert_rules(table, total)
    top = table.xpath("./w:tr[1]/w:tc[1]/w:tcPr/w:tcBorders/w:top")[0]
    top.set(qn("w:sz"), "6")
    with pytest.raises(AssertionError):
        assert_rules(table, total)


def test_image_grid_and_unit_boundaries():
    d, t = fixture("合计")
    t.cell(0, 0).text = ""
    t.cell(0, 0).paragraphs[0].add_run().add_picture(
        str(SKILL / "templates/writing/response.png")
    )
    p = d.add_paragraph("共 ", style="Body Text")
    p.add_run("12")
    p.add_run(" 组，频率为100\u00a0Hz，转速为1\u202f500\u00a0r/min。")
    layout(d)
    assert not t._tbl.xpath(".//w:tcBorders")
    assert p.text == "共12组，频率为100 Hz，转速为1 500 r/min。"
    assert p._p.xpath("./w:pPr/w:autoSpaceDN/@w:val") == ["0"]


def test_link_preserves_target():
    d = Document()
    p = d.add_paragraph("按", style="Body Text")
    link = node("hyperlink", anchor="eq-mean")
    for value in ("式", "\u00a01.1"):
        run = node("r")
        run.get_or_add_rPr().append(node("color", val="0000FF", themeColor="accent1"))
        run.text = value
        link.append(run)
    p._p.append(link)
    p.add_run("计算")
    layout(d)
    assert p.text == "按式（1.1）计算"
    assert link.get(qn("w:anchor")) == "eq-mean"
    assert link.xpath(".//w:color/@w:val") == ["000000", "000000"]
    assert not link.xpath(".//w:color/@w:themeColor")


def test_spacing_around_equation_and_technical_terms():
    d = Document()
    p = d.add_paragraph("共 12 组，使用 Quarto 计算", style="Body Text")
    p._p.append(OxmlElement("m:oMath"))
    p.add_run("，间隔 20 ms 时记录 3 次。")
    layout(d)
    assert p.text == "共12组，使用Quarto计算，间隔20 ms时记录3次。"
    assert len(p._p.xpath("./m:oMath")) == 1


@pytest.mark.skipif(not shutil.which("quarto"), reason="Quarto CLI not installed")
@pytest.mark.parametrize("kind", ["book", "paper", "svg"])
def test_rendered_examples(tmp_path, kind):
    folder = tmp_path / "example"
    subprocess.run(
        [sys.executable, str(SKILL / "scripts/start.py"), kind, str(folder)], check=True
    )
    source = {"paper": ["paper.qmd"], "svg": ["flow.qmd"], "book": []}[kind]
    if kind == "paper":
        with (folder / "paper.qmd").open("a", encoding="utf-8") as f:
            f.write("\n\n在项目目录启动`codex`。\n\n```text\ncodex\n```\n")
    subprocess.run(
        ["quarto", "render", *source, "--to", "docx", "--no-execute"],
        cwd=folder,
        check=True,
    )
    src = (
        next((folder / "_book").glob("*.docx"))
        if kind == "book"
        else (folder / source[0]).with_suffix(".docx")
    )
    assert_no_break_spaces_absent(src)
    out = tmp_path / "report.docx"
    subprocess.run(
        [
            sys.executable,
            str(SKILL / "scripts/word_report.py"),
            str(src),
            str(out),
            "--layout-only",
        ],
        check=True,
    )
    assert_no_break_spaces_absent(out)
    doc = Document(out)
    xp = doc._element.xpath
    if kind == "paper":
        assert xp(
            '//w:p[.//w:t="在项目目录启动"]//w:r[w:t="codex"]/w:rPr/w:rStyle/@w:val'
        ) == ["VerbatimChar"]
        inline = doc.styles["Verbatim Char"]
        assert inline.font.name is None and inline.font.size is None
        assert not inline.element.xpath("./w:rPr/w:rFonts")
        block = doc.styles["Source Code"]
        assert block.font.name == "Consolas" and block.font.size.pt == 11
        subtitle = doc.styles["Subtitle"].element
        assert subtitle.xpath("./w:rPr/w:rFonts/@w:eastAsia") == ["黑体"]
        assert not subtitle.xpath("./w:rPr/w:rFonts/@w:eastAsiaTheme")
    assert xp("//w:hyperlink/@w:anchor")
    assert set(xp("//w:hyperlink/@w:anchor")) <= set(xp("//w:bookmarkStart/@w:name"))
    assert set(xp("//w:hyperlink//w:color/@w:val")) == {"000000"}
    body = "".join(
        p.text for p in doc.paragraphs if not p.style.name.startswith("Heading")
    )
    assert not re.search(r"[一-鿿]\s+\d|\d\s+[一-鿿]|@(fig|tbl|eq|sec)-", body)
    tables = xp("//w:tbl[w:tr[1]/w:trPr/w:tblHeader]")
    assert len(tables) == {"book": 2, "paper": 1, "svg": 0}[kind]
    for i, t in enumerate(tables):
        assert_rules(t, i == 1)
    if kind == "book":
        assert "式（1.1）" in body and "表1-2" in body and "12 mm" in body
        assert xp(
            '//w:r[w:rPr/w:vertAlign[@w:val="superscript"]]/w:t/text()'
        ) == ["[1]"]
        assert xp('//w:p[w:pPr/w:pStyle[@w:val="Bibliography"]]//w:t/text()')[0].startswith("[1] ")
        assert tables[0].xpath(".//w:p[.//w:drawing]/w:pPr/w:spacing/@w:before") == [
            "80"
        ]
    img = folder / ("flow.svg" if kind == "svg" else "response.png")
    with ZipFile(out) as z:
        assert img.read_bytes() in [
            z.read(n) for n in z.namelist() if n.startswith("word/media/")
        ]


@pytest.mark.skipif(not shutil.which("quarto"), reason="Quarto CLI not installed")
def test_direct_svg_example_defaults_to_docx(tmp_path):
    examples = tmp_path / "examples"
    examples.mkdir()
    for name in ("flow.qmd", "flow.svg"):
        shutil.copyfile(SKILL / "examples" / name, examples / name)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copyfile(SKILL / "scripts/spaces.lua", scripts / "spaces.lua")
    template = tmp_path / "templates/format/reference.docx"
    template.parent.mkdir(parents=True)
    shutil.copyfile(SKILL / "templates/format/reference.docx", template)

    subprocess.run(
        ["quarto", "render", str(examples / "flow.qmd"), "--no-execute"],
        cwd=tmp_path,
        check=True,
    )
    out = examples / "flow.docx"
    document = Document(out)
    assert document._element.xpath("//w:drawing")
    texts = [
        "".join(p.xpath(".//w:t/text()")) for p in document._element.xpath("//w:p")
    ]
    assert any("如图1所示" in t for t in texts)
    assert any(t.startswith("图1:") for t in texts)
    assert_no_break_spaces_absent(out)
    with ZipFile(out) as z:
        native_svg = [
            z.read(n)
            for n in z.namelist()
            if n.startswith("word/media/") and n.endswith(".svg")
        ]
    assert (examples / "flow.svg").read_bytes() in native_svg
