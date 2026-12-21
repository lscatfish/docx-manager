"""verify 产物级按 profile [styles] 认段落，不认内置模板的 styleId（阶段 7，d1）。

回归用一个**真的换了样式名**的小项目（tests/verify_fixtures.py）：基准模板的样式全改成中文名
（"报告正文""图题"…），profile 的 [styles] 指向这些名字。以前 verify 写死 BodyText / FigureCaption 这组
styleId，在这样的项目上：直接格式与题注相邻两条规则静默跳过（下面的反样一条都报不出来），代码块被误报
软回车，带显式 vertAlign 的引用上标被误报成直接上下标；表格单元格里的段落与嵌套表格则根本不在检查范围内。
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from docx.oxml.ns import qn

from verify_fixtures import RENAMES, build, make_renamed_project, verify


@pytest.fixture(scope="module")
def renamed(tmp_path_factory):
    """样式名全是中文的项目，构建一次，全模块共用。"""
    root = make_renamed_project(tmp_path_factory.mktemp("renamed-styles"))
    docx = build(root, root / "build" / "renamed.docx")
    return root, docx


def _errors(c) -> list[str]:
    return [d.format_text() for d in c.items if d.severity == "error"]


def _hits(c, rid: str) -> list:
    return [d for d in c.items if d.rule_id == rid]


def _body_p_index(p) -> int:
    """段落在 body 的直接 w:p 子元素里的序号（1 起）——产物级坐标 /w:document/w:body/w:p[N]。"""
    body = p._p.getparent()
    return [el for el in body if el.tag == qn("w:p")].index(p._p) + 1


def _open_copy(docx: Path, dst: Path):
    shutil.copy(docx, dst)
    from docx import Document

    return Document(str(dst))


def _set_superscript(run) -> None:
    """给 run 加显式的 w:vertAlign superscript（Word 给带字符样式的上标 run 就这么写）。"""
    from docx.oxml import OxmlElement

    vert = OxmlElement("w:vertAlign")
    vert.set(qn("w:val"), "superscript")
    run.get_or_add_rPr().append(vert)


def test_renamed_template_is_clean_and_the_styles_really_are_renamed(renamed):
    """干净构建 0 error；产物里的样式名确实是中文的——干净不是因为规则跳过了这些段落。
    （旧代码在这里报一条假 error：代码块的两行 w:br 被当成软回车——允许 w:br 的样式也是写死的。）"""
    root, docx = renamed
    c = verify(docx, root)
    assert _errors(c) == [], _errors(c)

    from docx import Document

    d = Document(str(docx))
    used = {p.style.style_id for p in d.paragraphs}
    assert {RENAMES["Body Text"], RENAMES["Figure Caption"], RENAMES["Code Block"]} <= used
    assert not used & {"BodyText", "FigureCaption", "CodeBlock", "Heading1", "Keywords"}


def test_soft_return_in_body_is_reported_by_renamed_style(renamed, tmp_path):
    root, docx = renamed
    d = _open_copy(docx, tmp_path / "soft.docx")
    target = next(p for p in d.paragraphs if p.style.style_id == RENAMES["Body Text"])
    target.add_run().add_break()  # 拿软回车垫行
    d.save(str(tmp_path / "soft.docx"))
    hits = _hits(verify(tmp_path / "soft.docx", root), "DOCX/SOFT-RETURN")
    assert len(hits) == 1, [h.format_text() for h in hits]
    assert str(hits[0].location) == (
        f"docx:word/document.xml#/w:document/w:body/w:p[{_body_p_index(target)}]"
    )


def test_direct_format_in_body_is_reported_by_renamed_style(renamed, tmp_path):
    """正文样式叫"报告正文"而不是 BodyText：直接格式照样要报（旧代码只认 BodyText，静默跳过）。"""
    root, docx = renamed
    d = _open_copy(docx, tmp_path / "direct.docx")
    target = next(p for p in d.paragraphs if p.style.style_id == RENAMES["Body Text"] and p.runs)
    target.runs[0].bold = True
    d.save(str(tmp_path / "direct.docx"))
    hits = _hits(verify(tmp_path / "direct.docx", root), "DOCX/DIRECT-FORMAT")
    assert len(hits) == 1, [h.format_text() for h in hits]
    assert RENAMES["Body Text"] in hits[0].message
    assert str(hits[0].location).endswith(f"/w:p[{_body_p_index(target)}]")


def test_caption_away_from_figure_is_reported_by_renamed_style(renamed, tmp_path):
    """图题样式叫"图题"而不是 FigureCaption：图题上面不是图，照样要报（旧代码静默跳过）。"""
    root, docx = renamed
    d = _open_copy(docx, tmp_path / "caption.docx")
    anchor = next(p for p in d.paragraphs if p.style.style_id == RENAMES["Body Text"] and p.runs)
    nxt = anchor._p.getnext()
    from docx.text.paragraph import Paragraph

    stray = Paragraph(nxt, anchor._parent).insert_paragraph_before(
        "图9 孤立的图题", style=RENAMES["Figure Caption"]
    )
    d.save(str(tmp_path / "caption.docx"))
    hits = _hits(verify(tmp_path / "caption.docx", root), "DOCX/CAPTION-ADJACENCY")
    assert len(hits) == 1, [h.format_text() for h in hits]
    assert "图题 '图9 孤立的图题' 上方不是图" in hits[0].message
    assert str(hits[0].location).endswith(f"/w:p[{_body_p_index(stray)}]")


def test_citation_character_style_with_renamed_name_is_not_direct_subscript(renamed):
    """引用上标经 profile 的 citation 字符样式（这里叫"文献引用标注"）施加：不报 TEXT-SUBSCRIPT /
    DIRECT-FORMAT（旧代码在这里并不误报——渲染器写的 run 只有 rStyle；会误报的是下面那个带显式
    vertAlign 的反样）。"""
    root, docx = renamed
    import zipfile

    xml = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")
    assert f'w:rStyle w:val="{RENAMES["Citation"]}"' in xml, "样例应有带上标字符样式的引用 run"
    c = verify(docx, root)
    rids = sorted(d.rule_id for d in c.items)
    assert "DOCX/TEXT-SUBSCRIPT" not in rids and "DOCX/DIRECT-FORMAT" not in rids, [
        d.format_text() for d in c.items
    ]


def test_superscript_from_renamed_character_style_is_not_bare_vert_align(renamed, tmp_path):
    """Word 写出的文档里，带字符样式的上标 run 常常同时带着显式的 w:vertAlign：上标来自样式，不是
    "裸的直接格式"，不该报 TEXT-SUBSCRIPT。旧代码写死 rStyle in ("Citation", FootnoteReference, Hyperlink)，
    字符样式一改名就报。对照：同一个文档里给正文 run 加裸的 vertAlign 必须照报（否则这条测试没有检验力）。"""
    root, docx = renamed
    d = _open_copy(docx, tmp_path / "sup.docx")
    cited = next(
        r
        for p in d.paragraphs
        for r in p.runs
        if r._r.rPr is not None
        and r._r.rPr.find(qn("w:rStyle")) is not None
        and r._r.rPr.find(qn("w:rStyle")).get(qn("w:val")) == RENAMES["Citation"]
    )
    _set_superscript(cited._r)
    d.save(str(tmp_path / "styled.docx"))
    c = verify(tmp_path / "styled.docx", root)
    assert not _hits(c, "DOCX/TEXT-SUBSCRIPT"), [h.format_text() for h in c.items]

    bare = next(p for p in d.paragraphs if p.style.style_id == RENAMES["Body Text"] and p.runs)
    _set_superscript(bare.runs[-1]._r)
    d.save(str(tmp_path / "bare.docx"))
    hits = _hits(verify(tmp_path / "bare.docx", root), "DOCX/TEXT-SUBSCRIPT")
    assert len(hits) == 1 and str(hits[0].location).endswith(f"/w:p[{_body_p_index(bare)}]"), [
        h.format_text() for h in hits
    ]


def test_table_cell_paragraphs_are_in_scope(renamed, tmp_path):
    """单元格里的段落也逐段查：软回车报在单元格段落的 xpath 上；空段堆叠按单元格各自数。"""
    root, docx = renamed
    d = _open_copy(docx, tmp_path / "cell.docx")
    cell = d.tables[0].rows[1].cells[0]
    cell.paragraphs[0].add_run().add_break()
    cell.add_paragraph("")
    cell.add_paragraph("")
    d.save(str(tmp_path / "cell.docx"))
    c = verify(tmp_path / "cell.docx", root)
    xp = "/w:document/w:body/w:tbl[1]/w:tr[2]/w:tc[1]"
    soft = _hits(c, "DOCX/SOFT-RETURN")
    assert [str(h.location) for h in soft] == [f"docx:word/document.xml#{xp}/w:p[1]"], [
        h.format_text() for h in soft
    ]
    empty = _hits(c, "DOCX/EMPTY-PARA-RUN")
    assert [str(h.location) for h in empty] == [f"docx:word/document.xml#{xp}/w:p[2]"], [
        h.format_text() for h in empty
    ]
    assert "连续 2 个空段垫行" in empty[0].message


def test_nested_table_and_its_cells_are_in_scope(renamed, tmp_path):
    """嵌套表格：单元格里的段落逐段查，表格本身也查三线表 / 表头；坐标一路指到嵌套表格。"""
    root, docx = renamed
    d = _open_copy(docx, tmp_path / "nested.docx")
    cell = d.tables[0].rows[1].cells[1]
    inner = cell.add_table(rows=2, cols=2)
    for row in inner.rows:
        for c in row.cells:
            c.paragraphs[0].add_run("内嵌")
    inner.rows[1].cells[0].paragraphs[0].add_run().add_break()
    d.save(str(tmp_path / "nested.docx"))
    c = verify(tmp_path / "nested.docx", root)
    xp = "docx:word/document.xml#/w:document/w:body/w:tbl[1]/w:tr[2]/w:tc[2]/w:tbl[1]"
    soft = [str(h.location) for h in _hits(c, "DOCX/SOFT-RETURN")]
    assert xp + "/w:tr[2]/w:tc[1]/w:p[1]" in soft, soft
    assert [str(h.location) for h in _hits(c, "DOCX/TABLE-HEADER")] == [xp]
    assert [str(h.location) for h in _hits(c, "DOCX/TABLE-BORDER")] == [xp]


def test_paragraphs_in_neighbouring_cells_are_not_one_empty_run(renamed):
    """相邻单元格各有一个空段（附录表格的空格栏）不是"连续空段垫行"。"""
    root, docx = renamed
    c = verify(docx, root)
    assert not _hits(c, "DOCX/EMPTY-PARA-RUN"), [d.format_text() for d in c.items]
