"""verify 版面级：字体回退与孤标题真的会触发；文档级检查的坐标（阶段 7，d1 / d3）。

两条规则以前都是"登记为 active、实际从不触发"：
- PDF/FONT-UNEXPECTED：pypdfium2 ≥ 5.1 没有 PdfObject.font 了，异常被吞，"用到的字体"永远是空集；
  期望集合还是一张写死的字体表。现在字体真的读出来，期望集合取自项目模板 + profile。
- PDF/ORPHAN-HEADING：标题清单取自角色的 label（角色没有这个键），永远是空的。现在取自产物的标题段落；
  页眉页脚按页边距排除在正文行之外。
PDF 用 pypdf 现合成（ASCII 文字），不依赖 Word / LibreOffice。真实 Word 导出的核对放在文件末尾（word 标记）。
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

import pytest

from docxmgr import rules_builtin
from docxmgr.assets import project_fonts
from docxmgr.diagnostics import Collector
from docxmgr.verify import _expected_fonts, heading_texts, verify_docx, verify_pdf
from helpers import _run
from verify_fixtures import build, load, rewrite_docx, synth_pdf, zip_parts

EXAMPLES = Path(__file__).parents[1] / "examples"
ZH = EXAMPLES / "acceptance-report"
EN = EXAMPLES / "sensor-calibration"
TNR = (
    "ABCDEF+TimesNewRomanPSMT"  # 基准模板的西文字体，带子集前缀（Word / LibreOffice 导出都这么写）
)
# 模板没声明的字体。也带子集前缀：不带的话 pdfium 把它当"标准 14 字体"改名叫 Helvetica
ARIAL = "ABCDEF+ArialMT"
MARGINS = (56.7, 56.7)  # 20 mm 页边距，磅
HEADINGS = ["1 Overview", "2.1 Test method", "3 Results"]


def _verdict(pdf: Path, root: Path, **kw) -> tuple[list[str], dict]:
    proj, _ = load(root)
    c = Collector()
    info = verify_pdf(pdf, proj, c, backend="word", **kw)
    hits = [f"{d.rule_id}@{d.location}" for d in c.items if d.rule_id != "PDF/PAGE-COUNT"]
    return hits, info


# ---------------- 字体回退 ----------------


def test_unexpected_font_is_reported_at_its_first_page(tmp_path):
    """模板没声明的字体要报，位置是它首次出现的页（以前固定报第 1 页——而且以前根本报不出来）。"""
    pdf = synth_pdf(
        tmp_path / "f.pdf",
        [
            [("SimSun", "page one body", 100)],
            [("SimSun", "page two body", 100), (ARIAL, "fallback glyph", 300)],
            [(ARIAL, "still fallback", 120)],
        ],
    )
    hits, info = _verdict(pdf, ZH)
    assert hits == ["PDF/FONT-UNEXPECTED@pdf:page2"], hits
    assert info["fonts"] == [ARIAL, "SimSun"]
    assert info["fonts_unreadable"] == 0 and info["fonts_judged"] is True


@pytest.mark.parametrize(
    "font",
    [
        "SimSun",  # 基线 profile 的 extra_fonts（宋体的英文名）
        "SimHei",
        "BCDFEE+SimHei",  # 子集前缀
        TNR,  # 模板的西文字体：PostScript 名 + 子集前缀
        "Calibri-Bold",  # 样式变体：按前缀算同一家
        "Calibri-Light",  # 模板里另一个样式声明的
        "BCDJEE+CambriaMath",  # profile 的 layout.math.font（公式字体不在任何样式里）
        "Calibri",  # 模板里只经主题引用（asciiTheme="majorHAnsi" → 主题 majorFont 的西文字体）
    ],
)
def test_fonts_the_template_or_profile_declares_are_accepted(tmp_path, font):
    hits, _ = _verdict(synth_pdf(tmp_path / "ok.pdf", [[(font, "body", 100)]]), ZH)
    assert hits == [], hits


def test_blank_text_objects_do_not_count_as_font_usage(tmp_path):
    """Word 导出的 PDF 里，制表符 / 空白文字对象会随便挂一个字体（实测 ArialMT、MS Mincho）：
    没有可见字形，不算"用了这个字体"。"""
    pdf = synth_pdf(tmp_path / "w.pdf", [[(ARIAL, "   ", 100), ("SimSun", "body", 120)]])
    hits, info = _verdict(pdf, ZH)
    assert hits == [] and info["fonts"] == ["SimSun"], (hits, info)


def test_extra_fonts_rule_param_decides_what_is_expected(tmp_path):
    """规则参数 extra_fonts 由 profile 给。同一份 PDF（黑体的英文名）——基线登记了它，不报；
    项目自己的 profile 把参数清空就报；登记别的字体，别的字体就不报。"""
    root = tmp_path / "p"
    shutil.copytree(ZH, root, ignore=shutil.ignore_patterns("build"))
    pdf = synth_pdf(tmp_path / "heiti.pdf", [[("SimHei", "body", 100)]])
    assert _verdict(pdf, root)[0] == []

    manifest = root / "document.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            '[profile]\nname = "zh-technical-report"', '[profile]\npath = "profile.toml"'
        ),
        encoding="utf-8",
    )

    def profile(extra: str) -> None:
        (root / "profile.toml").write_text(
            'schema_version = 1\n\n[profile]\nid = "own"\nversion = "0.1.0"\ntitle = "项目自己的"\n'
            'extends = "zh-technical-report"\n\n[rules."PDF/FONT-UNEXPECTED".params]\n'
            f"extra_fonts = {extra}\n",
            encoding="utf-8",
        )

    profile("[]")
    assert _verdict(pdf, root)[0] == ["PDF/FONT-UNEXPECTED@pdf:page1"]

    profile('["ArialMT"]')
    arial = synth_pdf(tmp_path / "arial.pdf", [[(ARIAL, "body", 100)]])
    assert _verdict(arial, root)[0] == []
    assert _verdict(pdf, root)[0] == ["PDF/FONT-UNEXPECTED@pdf:page1"]


def test_template_without_readable_fonts_is_not_judged(tmp_path):
    """Q20 的保守做法：模板里一个字体都读不到就没有依据，期望集合残缺——宁可不报，不猜。"""
    proj, _ = load(ZH)
    broken = tmp_path / "template.docx"
    broken.write_bytes(proj.manifest.template_path.read_bytes()[:200])  # 截断的 zip
    proj.manifest.template_path = broken
    assert _expected_fonts(proj)[2] is False
    pdf = synth_pdf(tmp_path / "x.pdf", [[(ARIAL, "body", 100)]])
    c = Collector()
    info = verify_pdf(pdf, proj, c, backend="word")
    assert info["fonts"] == [ARIAL] and info["fonts_judged"] is False
    assert "PDF/FONT-UNEXPECTED" not in [d.rule_id for d in c.items]


def test_project_fonts_theme_flag_resolves_only_theme_latin_fonts():
    """默认（SVG 字体检查用的）行为不变；theme=True 多出来的只能是主题里的西文字体。"""
    proj, _ = load(ZH)
    base = project_fonts(proj)
    themed = project_fonts(proj, theme=True)
    assert base and themed >= base and themed != base
    with zipfile.ZipFile(proj.manifest.template_path) as z:
        theme = z.read("word/theme/theme1.xml").decode("utf-8")
    latin = {m.lower() for m in re.findall(r'<a:latin typeface="([^"]+)"', theme)}
    assert (themed - base) <= latin, (themed - base, latin)


# ---------------- 孤标题 ----------------


def test_orphan_heading_is_reported_on_its_page(tmp_path):
    """第 1 页正文最后一行是标题 → 报在第 1 页。页脚（页码）在它下面、页眉的文字恰好也是一个标题：
    两者都在页边距之外，不算正文行。"""
    pdf = synth_pdf(
        tmp_path / "o.pdf",
        [
            [
                (TNR, "1 Overview", 30),  # 页眉
                (TNR, "body text line", 100),
                (TNR, "2.1 Test method", 600),  # 本页最后一行正文
                (TNR, "7", 815),  # 页脚
            ],
            [(TNR, "The method is described below.", 100)],
        ],
    )
    hits, _ = _verdict(pdf, ZH, headings=HEADINGS, body_margins_pt=MARGINS)
    assert hits == ["PDF/ORPHAN-HEADING@pdf:page1"], hits


def test_heading_in_the_middle_or_on_the_last_page_is_not_orphan(tmp_path):
    pdf = synth_pdf(
        tmp_path / "n.pdf",
        [
            [(TNR, "2.1 Test method", 100), (TNR, "body follows on the same page", 120)],
            [(TNR, "3 Results", 800)],  # 最后一页：后面没有页了
        ],
    )
    assert _verdict(pdf, ZH, headings=HEADINGS, body_margins_pt=MARGINS)[0] == []


def test_body_line_that_merely_starts_like_a_heading_is_not_orphan(tmp_path):
    pdf = synth_pdf(
        tmp_path / "b.pdf",
        [
            [
                (TNR, "body", 100),
                (TNR, "2.1 Test methodology differs between labs.", 600),
            ],
            [(TNR, "more body", 100)],
        ],
    )
    assert _verdict(pdf, ZH, headings=HEADINGS, body_margins_pt=MARGINS)[0] == []


def test_wrapped_heading_counted_by_its_first_line(tmp_path):
    """标题太长折了行：留在页末的是它的第一行（够长、而且是标题的开头），也算孤标题。"""
    long_heading = "4 Verification of the complete calibration procedure of the sensor"
    pdf = synth_pdf(
        tmp_path / "w.pdf",
        [
            [
                (TNR, "body", 100),
                (TNR, "4 Verification of the complete calibration", 600),
            ],
            [(TNR, "procedure of the sensor", 100), (TNR, "body", 120)],
        ],
    )
    hits, _ = _verdict(pdf, ZH, headings=[long_heading], body_margins_pt=MARGINS)
    assert hits == ["PDF/ORPHAN-HEADING@pdf:page1"], hits


def test_headings_come_from_the_product_by_profile_styles(tmp_path_factory):
    """标题清单取自产物里样式映射到 heading.N 的段落（不是角色的 label——那个键不存在）。"""
    out = tmp_path_factory.mktemp("en-docx") / "en.docx"
    build(EN, out)
    proj, docs = load(EN)
    stats = verify_docx(out, proj, docs, Collector())
    heading = next(h for h in stats["headings"] if h.isascii() and len(h) > 4)
    assert heading_texts(out, proj) == stats["headings"]
    pdf = synth_pdf(
        out.parent / "orphan.pdf",
        [
            [(TNR, "body", 100), (TNR, heading, 600)],
            [(TNR, "body on the next page", 100)],
        ],
    )
    c = Collector()
    verify_pdf(pdf, proj, c, backend="word", headings=stats["headings"], body_margins_pt=MARGINS)
    orphans = [d for d in c.items if d.rule_id == "PDF/ORPHAN-HEADING"]
    assert len(orphans) == 1 and orphans[0].location.page == 1, [d.format_text() for d in c.items]
    assert heading.split()[-1] in orphans[0].message


# ---------------- 产物级：节的页码、重复表头、坐标 ----------------


@pytest.fixture(scope="module")
def zh_docx(tmp_path_factory):
    out = tmp_path_factory.mktemp("zh-docx") / "zh.docx"
    build(ZH, out)
    return out


def _docx_texts(c, rid: str) -> list[str]:
    return [d.format_text() for d in c.items if d.rule_id == rid]


def test_section_numbering_matches_roles_on_a_clean_build(zh_docx):
    from verify_fixtures import verify

    c = verify(zh_docx, ZH)
    assert _docx_texts(c, "DOCX/SECTION-NUMBERING") == []
    with zipfile.ZipFile(zh_docx) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert '<w:pgNumType w:fmt="upperRoman" w:start="1"/>' in xml  # 摘要节：大写罗马数字、从 1 起


@pytest.mark.parametrize(
    ("broken", "xpath", "message"),
    [
        # 摘要节（第 2 节）：upperRoman + start=1 → 改成 decimal
        (
            '<w:pgNumType w:fmt="upperRoman" w:start="1"/>',
            '<w:pgNumType w:fmt="decimal" w:start="1"/>',
            "第 2 节（部件 abstract，角色 abstract）页码 fmt='decimal', start='1'，"
            "角色设定 fmt='upperRoman', start=1",
        ),
        # 第一个正文节（第 4 节）：decimal + start=1 → 丢了重启
        (
            '<w:pgNumType w:fmt="decimal" w:start="1"/>',
            '<w:pgNumType w:fmt="decimal"/>',
            "第 4 节（部件 ch-overview，角色 body）页码 fmt='decimal'，角色设定 fmt='decimal', start=1",
        ),
    ],
)
def test_section_numbering_mismatch_is_reported_at_its_section(
    zh_docx, tmp_path, broken, xpath, message
):
    from verify_fixtures import verify

    out = rewrite_docx(
        zh_docx,
        tmp_path / "sec.docx",
        {"word/document.xml": lambda s: s.replace(broken, xpath, 1)},
    )
    hits = [d for d in verify(out, ZH).items if d.rule_id == "DOCX/SECTION-NUMBERING"]
    assert len(hits) == 1 and hits[0].severity == "error", [h.format_text() for h in hits]
    assert message in hits[0].message
    n = 2 if "upperRoman" in broken else 4
    assert str(hits[0].location) == f"docx:word/document.xml#(//w:sectPr)[{n}]/w:pgNumType"


def test_table_without_repeated_header_is_reported_in_docx_level(zh_docx, tmp_path):
    """首行没设 tblHeader：产物级规则 DOCX/TABLE-HEADER，位置是那张表。以前挂在 PDF/TABLE-SPLIT 名下
    （规则 ID 说在 pdf 级，其实在 docx 级查）。"""
    from verify_fixtures import verify

    out = rewrite_docx(
        zh_docx,
        tmp_path / "hdr.docx",
        {"word/document.xml": lambda s: s.replace("<w:tblHeader/>", "", 1)},
    )
    hits = [d for d in verify(out, ZH).items if d.rule_id == "DOCX/TABLE-HEADER"]
    assert len(hits) == 1 and hits[0].severity == "warn", [h.format_text() for h in hits]
    m = re.fullmatch(
        r"docx:word/document\.xml#/w:document/w:body/w:tbl\[(\d+)\]", str(hits[0].location)
    )
    assert m, str(hits[0].location)
    assert "首行未设 tblHeader" in hits[0].message and f"表 {m.group(1)}：" in hits[0].message
    # 反面对照：原样产物里这张表有 tblHeader，不报
    assert not _docx_texts(verify(zh_docx, ZH), "DOCX/TABLE-HEADER")


def test_table_header_rule_is_registered_where_it_fires(capsys):
    assert rules_builtin.STATUS["DOCX/TABLE-HEADER"] == "active"
    assert rules_builtin.STATUS["DOCX/SECTION-NUMBERING"] == "active"
    assert (
        rules_builtin.STATUS["PDF/TABLE-SPLIT"] == "planned"
    )  # 版面级的"跨页表格"还没实现，不再冒充
    assert _run(["rules", "list"]) == 0
    out = capsys.readouterr().out
    assert "DOCX/TABLE-HEADER" in out and "PDF/TABLE-SPLIT" not in out
    assert _run(["rules", "list", "--all"]) == 0
    assert "PDF/TABLE-SPLIT" in capsys.readouterr().out


def test_table_header_line_width_comes_from_profile(tmp_path):
    """表头下线的期望线宽读的是 profile 的 border_header_eighth_pt（渲染器读的同一个键）。
    以前读的是 schema 里不存在的 border_inner_eighth_pt：profile 改了线宽，verify 还按 6/8 磅报错。"""
    from verify_fixtures import verify

    root = tmp_path / "p"
    shutil.copytree(ZH, root, ignore=shutil.ignore_patterns("build"))
    (root / "profile.toml").write_text(
        'schema_version = 1\n\n[profile]\nid = "thick-header"\nversion = "0.1.0"\n'
        'title = "表头线加粗"\nextends = "zh-technical-report"\n\n'
        "[layout.table]\nborder_header_eighth_pt = 8\n",
        encoding="utf-8",
    )
    manifest = root / "document.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            '[profile]\nname = "zh-technical-report"', '[profile]\npath = "profile.toml"'
        ),
        encoding="utf-8",
    )
    out = build(root, root / "build" / "x.docx")
    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert 'w:bottom w:val="single" w:sz="8"' in xml, "产物里表头下线应是 8/8 磅"
    assert not _docx_texts(verify(out, root), "DOCX/TABLE-BORDER")


def test_document_level_checks_point_at_their_nodes(zh_docx, tmp_path):
    """文档级检查的坐标：能指到节点（集合）的带 xpath，不再只给部件。"""
    from verify_fixtures import verify

    toc = '//w:instrText[contains(., "TOC")]'

    def drop_math(s: str) -> str:
        return s.replace("<m:oMath>", "<m:xMath>").replace("</m:oMath>", "</m:xMath>")

    no_math = rewrite_docx(zh_docx, tmp_path / "math.docx", {"word/document.xml": drop_math})
    omml = [d for d in verify(no_math, ZH).items if d.rule_id == "DOCX/OMML-COUNT"]
    assert len(omml) == 1 and str(omml[0].location) == "docx:word/document.xml#//m:oMath"

    no_toc = rewrite_docx(
        zh_docx,
        tmp_path / "toc.docx",
        {"word/document.xml": lambda s: s.replace("TOC \\o", "XXX \\o", 1)},
    )
    missing = [d for d in verify(no_toc, ZH).items if d.rule_id == "DOCX/TOC-FIELD"]
    assert len(missing) == 1 and missing[0].severity == "error"
    assert str(missing[0].location) == f"docx:word/document.xml#{toc}"

    footers = zip_parts(zh_docx, "word/footer")
    assert footers, "基准模板应有页脚部件"
    no_page = rewrite_docx(
        zh_docx,
        tmp_path / "page.docx",
        {name: (lambda s: s.replace("PAGE", "PAGX")) for name in footers},
    )
    page = [d for d in verify(no_page, ZH).items if d.rule_id == "DOCX/PAGE-FIELD"]
    assert len(page) == 1 and str(page[0].location) == (
        f'docx:{footers[0]}#//w:instrText[contains(., "PAGE")]'
    )

    rels = "word/_rels/document.xml.rels"
    stray = (
        '<Relationship Id="rIdStray" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
        'Target="file:///elsewhere/attached.docx" TargetMode="External"/>'
    )
    linked = rewrite_docx(
        zh_docx,
        tmp_path / "rel.docx",
        {rels: lambda s: s.replace("</Relationships>", stray + "</Relationships>")},
    )
    ext = [d for d in verify(linked, ZH).items if d.rule_id == "DOCX/EXTERNAL-LINK"]
    assert len(ext) == 1 and "file:///elsewhere/attached.docx" in ext[0].message
    assert str(ext[0].location) == (
        'docx:word/_rels/document.xml.rels#//rel:Relationship[@Id="rIdStray"]'
    )


# ---------------- 真实渲染核对（需要桌面版 Word；普通运行不进）----------------


@pytest.mark.word
@pytest.mark.parametrize("name", ["acceptance-report", "sensor-calibration"])
def test_real_word_pdf_uses_only_declared_fonts_and_has_no_orphan(tmp_path, name):
    """本机 Word 实渲染的 PDF：只用了模板 / profile 声明过的字体，没有孤标题。
    这是字体回退检查"真的在读字体"的实证——以前 obj.font 取不到、集合为空，看起来也像通过。"""
    from docxmgr.cli import main
    from docxmgr.commands.verify import _body_margins_pt

    root = EXAMPLES / name
    out = tmp_path / f"{name}.docx"
    rc = main(["--quiet", "-C", str(root), "build", "--pdf", "--backend", "word", "-o", str(out)])
    assert rc == 0, rc
    proj, docs = load(root)
    headings = verify_docx(out, proj, docs, Collector())["headings"]
    c = Collector()
    info = verify_pdf(
        out.with_suffix(".pdf"),
        proj,
        c,
        backend="word",
        headings=headings,
        body_margins_pt=_body_margins_pt(out),
    )
    bad = [
        d.format_text()
        for d in c.items
        if d.rule_id in ("PDF/FONT-UNEXPECTED", "PDF/ORPHAN-HEADING")
    ]
    assert info["fonts"] and info["fonts_unreadable"] == 0 and info["fonts_judged"], info
    assert not bad, (info["fonts"], bad)
