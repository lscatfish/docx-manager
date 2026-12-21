"""解析器测试：规格（docs/markdown-spec.md）每种结构 → 中立模型的断言。"""

from __future__ import annotations

from docxmgr.md.model import (
    CodeBlock,
    Comment,
    Emph,
    Equation,
    Figure,
    FigureGroup,
    Heading,
    LineBreak,
    Link,
    ListBlock,
    Math,
    PageBreak,
    Para,
    Quote,
    Raw,
    RawBlock,
    Table,
    Text,
    XRef,
)
from docxmgr.md.parser import parse_markdown


def _text(nodes) -> str:
    return "".join(getattr(n, "text", "") for n in nodes)


def _types(nodes) -> list[str]:
    return [type(n).__name__ for n in nodes]


# ---------- 标题 ----------


def test_heading_levels_and_ids():
    doc = parse_markdown(
        "# 一级 {#sec:a}\n\n## 二级 {#sec:b}\n\n### 三级 {#sec:c}\n\n#### 四级\n", file="t.md"
    )
    hs = [b for b in doc.blocks if isinstance(b, Heading)]
    assert [h.level for h in hs] == [1, 2, 3, 4]
    assert [h.id for h in hs] == ["sec:a", "sec:b", "sec:c", None]
    assert _text(hs[0].children) == "一级"
    assert hs[3].children and _text(hs[3].children) == "四级"


def test_heading_src_lines_are_one_based():
    doc = parse_markdown("\n\n# 标题\n", file="t.md")
    h = doc.blocks[0]
    assert isinstance(h, Heading) and h.src.line_start == 3 and h.src.line_end == 4


def test_heading_without_id_keeps_full_text():
    doc = parse_markdown("# 总体设计\n", file="t.md")
    assert _text(doc.blocks[0].children) == "总体设计"


# ---------- 段落与行内 ----------


def test_inline_marks_and_math():
    doc = parse_markdown("含**粗体**、*斜体*、`代码`与公式$x_i$。\n", file="t.md")
    p = doc.blocks[0]
    assert isinstance(p, Para)
    assert _types(p.children) == [
        "Text",
        "Emph",
        "Text",
        "Emph",
        "Text",
        "Code",
        "Text",
        "Math",
        "Text",
    ]
    assert p.children[1].kind == "strong" and p.children[3].kind == "em"
    assert p.children[7].latex == "x_i"
    assert p.children[5].text == "代码"


def test_xref_and_cite_split():
    doc = parse_markdown("见[@fig:a]、[@tab:b]、[@eq:c@d]、[@sec:e]与[@T1; @T2]。\n", file="t.md")
    kinds = [
        (
            type(n).__name__,
            getattr(n, "kind", None),
            getattr(n, "keys", None),
            getattr(n, "target", None),
        )
        for n in doc.blocks[0].children
        if not isinstance(n, Text)
    ]
    assert kinds == [
        ("XRef", "fig", None, "a"),
        ("XRef", "tab", None, "b"),
        ("XRef", "eq", None, "c"),
        ("XRef", "sec", None, "e"),
        ("Cite", None, ["T1", "T2"], None),
    ]
    eq = next(n for n in doc.blocks[0].children if isinstance(n, XRef) and n.kind == "eq")
    assert eq.sub == "d"


def test_unknown_xref_prefix_still_emits_xref_for_profile_to_judge():
    doc = parse_markdown("见[@foo:bar]。\n", file="t.md")
    assert isinstance(doc.blocks[0].children[1], XRef) and doc.blocks[0].children[1].kind == "foo"


def test_link_and_inline_image_and_html():
    doc = parse_markdown("[文字](https://x.y) ![图](a.png) <b>粗</b>\n", file="t.md")
    ch = doc.blocks[0].children
    assert isinstance(ch[0], Link) and ch[0].href == "https://x.y"
    assert isinstance(ch[2], Raw) and ch[2].kind == "inline_image"
    assert isinstance(ch[4], Raw) and ch[4].kind == "html_inline"


def test_softbreak_between_source_lines():
    doc = parse_markdown("第一行\n第二行\n", file="t.md")
    assert "SoftBreak" in _types(doc.blocks[0].children)


def test_br_allowed_only_as_linebreak_node():
    doc = parse_markdown("| a |\n|---|\n| 甲<br>乙 |\n", file="t.md")
    t = doc.blocks[0]
    assert isinstance(t, Table)
    assert isinstance(t.rows[0][0].children[1], LineBreak)


# ---------- 图与图组 ----------


def test_single_figure_with_attrs():
    doc = parse_markdown("![系统构成](../assets/a.svg){#fig:arch width=100mm}\n", file="body/x.md")
    f = doc.blocks[0]
    assert isinstance(f, Figure)
    assert f.id == "fig:arch" and f.src_path == "../assets/a.svg" and f.width == "100mm"
    assert _text(f.caption) == "系统构成" and f.group is None
    assert f.src.line_start == 1


def test_figure_height_percent_and_url_decoded_path():
    doc = parse_markdown("![题](assets/%E4%B8%AD%E6%96%87.png){#fig:a height=50%}\n", file="t.md")
    f = doc.blocks[0]
    assert f.src_path == "assets/中文.png" and f.height == "50%"


def test_figure_group_two_subfigures_with_caption():
    src = "（a）输入 ![子图 a](a.png)\n（b）输出 ![子图 b](b.png)\n: 两路对比 {#fig:compare}\n"
    doc = parse_markdown(src, file="t.md")
    g = doc.blocks[0]
    assert isinstance(g, FigureGroup)
    assert g.id == "fig:compare" and _text(g.caption) == "两路对比"
    assert len(g.items) == 2
    assert [_text(f.caption) for f in g.items] == ["（a）输入 子图 a", "（b）输出 子图 b"]
    assert all(f.group is g for f in g.items)
    assert g.src.line_start == 1 and g.src.line_end == 4


def test_single_figure_plus_caption_line_is_group_of_one():
    doc = parse_markdown("![a](x.png)\n: 题注 {#fig:x}\n", file="t.md")
    assert isinstance(doc.blocks[0], FigureGroup) and len(doc.blocks[0].items) == 1


def test_two_figures_without_caption_still_group():
    doc = parse_markdown("![a](x.png)\n![b](y.png)\n", file="t.md")
    assert (
        isinstance(doc.blocks[0], FigureGroup)
        and len(doc.blocks[0].items) == 2
        and doc.blocks[0].caption == []
    )


def test_caption_after_text_is_not_a_caption():
    doc = parse_markdown("正文\n: 孤立题注\n", file="t.md")
    assert isinstance(doc.blocks[0], Para)


def test_detached_caption_becomes_plain_paragraph_for_linter():
    doc = parse_markdown("![a](x.png)\n\n: 题注\n", file="t.md")
    assert isinstance(doc.blocks[0], Figure)
    assert isinstance(doc.blocks[1], Para) and _text(doc.blocks[1].children).startswith(": 题注")


# ---------- 表格 ----------


def test_table_caption_columns_and_aligns():
    src = "| 序号 | 项目 | 数值 |\n|:---:|:---|---:|\n| 1 | 温度 | 25.0 |\n: 实测数据 {#tab:data}\n"
    doc = parse_markdown(src, file="t.md")
    t = doc.blocks[0]
    assert isinstance(t, Table)
    assert t.id == "tab:data" and _text(t.caption) == "实测数据"
    assert t.aligns == ["center", "left", "right"]
    assert len(t.header) == 1 and len(t.rows) == 1 and len(t.rows[0]) == 3
    assert _text(t.rows[0][2].children) == "25.0"


def test_table_caption_not_swallowed_when_table_has_more_rows():
    src = "| a |\n|---|\n| 1 |\n| 2 |\n: 题 {#tab:x}\n"
    t = parse_markdown(src, file="t.md").blocks[0]
    assert isinstance(t, Table) and len(t.rows) == 2 and t.id == "tab:x"


def test_table_cell_keeps_colon_prefix_when_not_last_row():
    src = "| a |\n|---|\n| : x |\n| 2 |\n"
    t = parse_markdown(src, file="t.md").blocks[0]
    assert isinstance(t, Table) and len(t.rows) == 2 and t.caption is None


def test_table_cell_with_inline_math_and_strong():
    src = "| 参数 | 值 |\n|---|---|\n| $K_p$ | **2.5** |\n"
    t = parse_markdown(src, file="t.md").blocks[0]
    cell0, cell1 = t.rows[0]
    assert isinstance(cell0.children[0], Math) and isinstance(cell1.children[0], Emph)


# ---------- 公式 ----------


def test_display_math_with_id_and_sub():
    src = "$$\ny = kx + b\n$$ {#eq:line}\n\n$$\nu = 1, \\\\\nv = 2\n$$ {#eq:stream sub}\n"
    doc = parse_markdown(src, file="t.md")
    eqs = [b for b in doc.blocks if isinstance(b, Equation)]
    assert eqs[0].id == "eq:line" and not eqs[0].sub and eqs[0].latex == "y = kx + b"
    assert eqs[1].id == "eq:stream" and eqs[1].sub
    assert eqs[1].latex == "u = 1, \\\\\nv = 2"


def test_display_math_without_id():
    doc = parse_markdown("$$\nE\n$$\n", file="t.md")
    assert isinstance(doc.blocks[0], Equation) and doc.blocks[0].id is None


def test_display_math_single_line_with_attrs():
    doc = parse_markdown("$$ a = 1 $$ {#eq:a}\n", file="t.md")
    e = doc.blocks[0]
    assert isinstance(e, Equation) and e.id == "eq:a" and e.latex == "a = 1"


def test_inline_math_requires_no_inner_space():
    doc = parse_markdown("$ x $ 与 $x$。\n", file="t.md")
    maths = [n for n in doc.blocks[0].children if isinstance(n, Math)]
    assert len(maths) == 1 and maths[0].latex == "x"


# ---------- 列表 / 引用 / 代码 / 注释 / 分页 ----------


def test_nested_list_structure():
    src = "- a\n- b\n  1. x\n  2. y\n- c\n"
    lst = parse_markdown(src, file="t.md").blocks[0]
    assert isinstance(lst, ListBlock) and not lst.ordered and len(lst.items) == 3
    nested = lst.items[1][1]
    assert isinstance(nested, ListBlock) and nested.ordered and len(nested.items) == 2
    assert _text(nested.items[0][0].children) == "x"


def test_ordered_list_start_number():
    lst = parse_markdown("3. a\n4. b\n", file="t.md").blocks[0]
    assert isinstance(lst, ListBlock) and lst.ordered and lst.start == 3


def test_blockquote_quote():
    q = parse_markdown("> 第一段\n>\n> 第二段\n", file="t.md").blocks[0]
    assert isinstance(q, Quote) and len(q.items) == 2


def test_fence_code_block_and_comment():
    src = "```python\nx = 1\n```\n\n<!-- 备注 -->\n"
    doc = parse_markdown(src, file="t.md")
    assert (
        isinstance(doc.blocks[0], CodeBlock)
        and doc.blocks[0].lang == "python"
        and doc.blocks[0].text == "x = 1"
    )
    assert isinstance(doc.blocks[1], Comment) and doc.blocks[1].text == "备注"


def test_pagebreak():
    doc = parse_markdown("上文\n\n\\pagebreak\n\n下文\n", file="t.md")
    assert isinstance(doc.blocks[1], PageBreak)


def test_disabled_constructs_are_kept_as_raw_blocks():
    doc = parse_markdown("<div>x</div>\n", file="t.md")
    kinds = [b.kind for b in doc.blocks if isinstance(b, RawBlock)]
    assert kinds == ["html_block"]


def test_disabled_hr_and_indented_code_become_paragraphs_but_are_lexed():
    """``hr``/``code`` 规则已关闭：``---`` 与 4 空格缩进不再成为块，退化为段落；由词法层报规则。"""
    doc = parse_markdown("---\n\n    缩进代码\n", file="t.md")
    assert all(isinstance(b, Para) for b in doc.blocks)
    rids = [r for r, *_ in doc.lex]
    assert "MD/UNSUPPORTED-HR" in rids and "MD/INDENTED-BLOCK" in rids


# ---------- 词法与文件事实 ----------


def test_lex_finds_rules_outside_fences():
    src = (
        "正文 ~~删除~~\n\n```\n~~代码里不算~~\n```\n\n<!-- ~~注释里不算~~ -->\n\n$$\n\\tag{1}\n$$\n"
    )
    doc = parse_markdown(src, file="t.md")
    rids = sorted({r for r, *_ in doc.lex})
    assert rids == ["MATH/TAG-NOT-ALLOWED", "MD/UNSUPPORTED-STRIKE"]


def test_lex_skips_fence_and_comment_bodies():
    src = "- [ ] 任务项\n\n<!-- [^1] -->\n"
    doc = parse_markdown(src, file="t.md")
    rids = [r for r, *_ in doc.lex]
    assert "MD/UNSUPPORTED-FOOTNOTE" not in rids


def test_bom_and_crlf_detection():
    doc = parse_markdown("\ufeff# a\n\nb\n", file="t.md")
    assert doc.bom and doc.newline == "lf"
    doc = parse_markdown("# a\r\n\r\nb\r\n", file="t.md")
    assert not doc.bom and doc.newline == "crlf" and isinstance(doc.blocks[0], Heading)


def test_full_syntax_fixture_parses_without_raw_blocks():
    from pathlib import Path

    text = (Path(__file__).parent / "fixtures" / "md" / "valid" / "full-syntax.md").read_text(
        encoding="utf-8"
    )
    doc = parse_markdown(text, file="full-syntax.md")
    raws = [b for b in doc.blocks if isinstance(b, RawBlock)]
    assert not raws, [(r.kind, r.raw[:40]) for r in raws]
    types_ = [type(b).__name__ for b in doc.blocks]
    for t in (
        "Heading",
        "Figure",
        "Table",
        "Equation",
        "FigureGroup",
        "Quote",
        "CodeBlock",
        "Comment",
        "PageBreak",
        "ListBlock",
    ):
        assert t in types_, t
    groups = [b for b in doc.blocks if isinstance(b, FigureGroup)]
    assert len(groups) == 1 and len(groups[0].items) == 2
