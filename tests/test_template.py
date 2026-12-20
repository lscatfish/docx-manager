from __future__ import annotations

from pathlib import Path

import docx

from docxmgr.diagnostics import Collector
from docxmgr.template.build import load_spec
from docxmgr.template.measure import measure_document
from helpers import init_project, load


def _spec(tmp_path: Path) -> Path:
    init_project(tmp_path)
    return tmp_path / "templates" / "base.toml"


def test_init_zh_and_en_projects_load_clean(tmp_path: Path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    init_project(a, title="设备验收报告")
    init_project(b, title="Sensor Calibration Report", language="en")
    for root in (a, b):
        c, proj = load(root)
        assert proj is not None, [d.format_text() for d in c.items]
        assert not c.has_error, [d.format_text() for d in c.items if d.severity == "error"]
        assert (root / "templates" / "base.docx").is_file()
        assert (root / "document.toml").is_file()
    pa, pb = load(a)[1], load(b)[1]
    assert pa.profile.id == "zh-technical-report" and pb.profile.id == "en-technical-report"
    assert pa.template_sha256() == pa.manifest.template_sha256
    assert pb.manifest.template_sha256 != pa.manifest.template_sha256


def test_generated_template_has_every_mapped_style(tmp_path: Path):
    init_project(tmp_path)
    _c, proj = load(tmp_path)
    assert proj is not None
    doc = docx.Document(str(tmp_path / "templates" / "base.docx"))
    names = {s.name for s in doc.styles}
    missing = {k: v for k, v in proj.profile.data["styles"].items() if v not in names}
    assert not missing, missing


def test_template_styles_carry_explicit_east_asian_fonts(tmp_path: Path):
    init_project(tmp_path)
    doc = docx.Document(str(tmp_path / "templates" / "base.docx"))
    for name in ("Heading 1", "Body Text", "Figure Caption", "TOC 1"):
        st = doc.styles[name]
        ea = st.element.rPr.rFonts.get(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia"
        )
        assert ea, name


def test_heading1_is_centered_black_bold_false_and_outline(tmp_path: Path):
    init_project(tmp_path)
    doc = docx.Document(str(tmp_path / "templates" / "base.docx"))
    h1 = doc.styles["Heading 1"]
    assert h1.paragraph_format.alignment == 1
    assert h1.font.bold is False
    assert h1.font.size.pt == 16
    assert h1.paragraph_format.space_before.pt == 40 and h1.paragraph_format.space_after.pt == 20
    assert h1.paragraph_format.keep_with_next is True


def test_spec_with_unknown_key_is_rejected_with_path(tmp_path: Path):
    spec = _spec(tmp_path)
    spec.write_text(
        spec.read_text(encoding="utf-8") + '\n[[styles]]\nname = "X"\ncolour = "FF0000"\n',
        encoding="utf-8",
    )
    c = Collector()
    assert load_spec(spec, c) is None
    text = " ".join(d.format_text() for d in c.items)
    assert "styles[31].colour" in text and "'color'" in text  # 路径 + 最近键建议


def test_measure_reports_page_and_styles(tmp_path: Path):
    init_project(tmp_path)
    text = measure_document(tmp_path / "templates" / "base.docx")
    assert "210.0×297.0" in text or "210" in text
    assert "`Heading 1`" in text and "template.toml 草稿" in text


def test_ooxml_numeric_attributes_are_integers(tmp_path: Path):
    """OOXML 的 w:sz/w:spacing/w:ind 等度量属性必须是整数（ST_HpsMeasure/ST_SignedTwipsMeasure）。
    10.5 磅曾写成 w:sz="21.0"，Word 行为未定义且 template show 崩溃。"""
    import re
    import zipfile

    init_project(tmp_path)
    xml = (
        zipfile.ZipFile(tmp_path / "templates" / "base.docx")
        .read("word/styles.xml")
        .decode("utf-8")
    )
    for attr in (
        "w:sz",
        "w:szCs",
        "w:before",
        "w:after",
        "w:line",
        "w:left",
        "w:hanging",
        "w:firstLine",
    ):
        for v in re.findall(rf'{attr}="([^"]+)"', xml):
            assert re.fullmatch(r"-?\d+", v), f"{attr}={v!r} 不是整数"


def test_template_show_runs_on_generated_docx(tmp_path: Path, capsys):
    from docxmgr.cli import main

    init_project(tmp_path)
    assert main(["template", "show", str(tmp_path / "templates" / "base.docx")]) == 0
    assert "Body Text" in capsys.readouterr().out
