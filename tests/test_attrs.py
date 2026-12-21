"""属性语法（ADR 009）：严格切分、位置白名单与取值、解析、lint / build 诊断。

每条新规则（MD/ATTR-*）有两层"能失败"的断言：
tests/fixtures/md/invalid/<规则>.md 反样（test_lint 的通用循环会跑），以及这里针对机制的断言——
切分器切不切得净、行内规则认不认、诊断的位置与级别、build 报不报。
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from docxmgr import rules_builtin
from docxmgr.assets import project_fonts
from docxmgr.config.profile import PROFILE_SCHEMA, Profile, resolve_rules
from docxmgr.diagnostics import Collector, Severity
from docxmgr.lint import run_lint
from docxmgr.md.attrs import (
    POSITIONS,
    WHITELIST,
    Variant,
    known_variants,
    looks_like_attr,
    split_attrs,
    validate_attrs,
)
from docxmgr.md.model import (
    Emph,
    Equation,
    Figure,
    FigureGroup,
    Heading,
    Link,
    ListBlock,
    Math,
    Para,
    Quote,
    Raw,
    SoftBreak,
    Span,
    Src,
    Table,
    Text,
    XRef,
    iter_inlines,
    iter_inlines_with_block,
    iter_spans,
    plain_text,
)
from docxmgr.md.parser import parse_markdown
from docxmgr.project import load_project
from docxmgr.render.document import build_project
from docxmgr.rules import REGISTRY
from helpers import _run, init_project
from test_lint import _Part, _profile, _Project

FIX = Path(__file__).parent / "fixtures" / "md"
ATTR_RULES = (
    "MD/ATTR-UNKNOWN-KEY",
    "MD/ATTR-BAD-VALUE",
    "MD/ATTR-UNKNOWN-VARIANT",
    "MD/ATTR-VARIANT-KIND",
    "MD/ATTR-FONT-UNKNOWN",
    "MD/ATTR-EXPLICIT",
    "MD/ATTR-SUSPECT",
)
DECLARED = {
    "note": Variant("note", "paragraph", "Note"),
    "compact": Variant("compact", "paragraph", "Compact"),
    "term": Variant("term", "character", "Term"),
}


# ---------------- 工具 ----------------


def _fields(attrs) -> dict:
    return {
        "id": attrs.id,
        "variants": attrs.variants,
        "flags": attrs.flags,
        "values": attrs.values,
    }


def _problems(body: str, position: str, **kw) -> list[tuple[str, str]]:
    """切分并校验 → [(规则, 项)]。去掉必然伴随的 EXPLICIT 提示（它只说明"用了显式键"）。"""
    attrs = split_attrs(body)
    assert attrs is not None, f"{body!r} 切不净，不是合法属性组"
    return [
        (p.rule_id, p.item)
        for p in validate_attrs(attrs, position, **kw)
        if p.rule_id != "MD/ATTR-EXPLICIT"
    ]


def _variants_profile() -> Profile:
    """zh 基线 + [variants]（内置 profile 不带变体：那是另一个任务的范围）。"""
    base = _profile()
    data = copy.deepcopy(base.data)
    data["variants"] = {n: {"kind": v.kind, "style": v.style} for n, v in DECLARED.items()}
    return Profile(path=None, name=base.name, data=data, chain=base.chain)


def _diags(src: str, profile: Profile | None = None):
    proj = _Project(profile or _profile())
    c = Collector()
    run_lint(proj, c, parts=[(_Part(), parse_markdown(src, file="t.md"))])  # type: ignore[arg-type]
    return c.items


def _attr_diags(src: str, profile: Profile | None = None):
    return [d for d in _diags(src, profile) if d.rule_id.startswith("MD/ATTR")]


def _hits(src: str) -> list[str]:
    return sorted(d.rule_id for d in _diags(src))


def _lex(doc, rid: str) -> list[tuple[int, int, str]]:
    return [(line, col, snip) for r, line, col, snip in doc.lex if r == rid]


def _lex_lines(doc, rid: str) -> list[int]:
    return [line for line, _c, _s in _lex(doc, rid)]


def _types(nodes) -> list[str]:
    return [type(n).__name__ for n in nodes]


# ---------------- A. 切分器 ----------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("#sec:a", {"id": "sec:a"}),
        ("#arch", {"id": "arch"}),  # 裸 slug（既有写法）
        ("#fig:compare", {"id": "fig:compare"}),
        (".hei", {"variants": ["hei"]}),
        (".黑体", {"variants": ["黑体"]}),
        ("bold", {"flags": {"bold": True}}),
        ("sub", {"flags": {"sub": True}}),
        ("numbered=false", {"flags": {"numbered": False}}),
        ("keep_next=true", {"flags": {"keep_next": True}}),
        ("width=100mm", {"values": {"width": "100mm"}}),
        ("size=12.5pt", {"values": {"size": "12.5pt"}}),
        ("font=黑体", {"values": {"font": "黑体"}}),
        ('font="Times New Roman"', {"values": {"font": "Times New Roman"}}),
        ("color=FF0000", {"values": {"color": "FF0000"}}),
        ("#eq:stream sub", {"id": "eq:stream", "flags": {"sub": True}}),
        (
            "#sec:h2 .note numbered=false",
            {"id": "sec:h2", "variants": ["note"], "flags": {"numbered": False}},
        ),
        ("colspan=2 valign=top", {"values": {"colspan": "2", "valign": "top"}}),
        (
            "  #sec:h2   .note  numbered=false ",
            {"id": "sec:h2", "variants": ["note"], "flags": {"numbered": False}},
        ),
    ],
)
def test_split_attrs_accepts_the_four_item_kinds(body, expected):
    attrs = split_attrs(body)
    assert attrs is not None, body
    assert _fields(attrs) == {"id": None, "variants": [], "flags": {}, "values": {}, **expected}
    assert attrs.raw == body and attrs.src is None


@pytest.mark.parametrize(
    "body",
    [
        "",  # 空组
        "   ",
        "{a}",  # 嵌套花括号
        "a}",
        "style:compact",  # 冒号不是等号
        "font:黑体",
        ".黑 体",  # 变体名里有空格：".黑" 之后多出一个切不出项目的 "体"
        ".kai 体",
        "#sec:a b:c",  # 前面合法、尾巴切不净 → 整组不算
        "size=",  # 空值
        'font="a b',  # 引号不闭合
        "a.b",  # 两项之间没有空格
        "a,b",
        "1 2 3",  # 数字不是键
        "说明 文字",  # 中文不是键
        "-flag",
        "=v",
        "#",
        ".",
        ".#a",
        "a b c!",
    ],
)
def test_split_attrs_rejects_groups_it_cannot_fully_split(body):
    assert split_attrs(body) is None, body


def test_split_attrs_later_item_wins_and_variants_do_not_repeat():
    attrs = split_attrs("bold italic bold=false size=12 size=14 .hei .hei")
    assert _fields(attrs) == {
        "id": None,
        "variants": ["hei"],
        "flags": {"bold": False, "italic": True},
        "values": {"size": "14"},
    }
    assert attrs.has("bold") and attrs.get("bold") is False
    assert attrs.get("size") == "14" and attrs.get("missing") is None
    moved = split_attrs("size=12 size")  # 同一键先给值、后写裸键：以最后的为准，只落在一处
    assert moved.values == {} and moved.flags == {"size": True}


def test_looks_like_attr_is_the_suspect_feature():
    assert looks_like_attr("style:compact") and looks_like_attr("a=1") and looks_like_attr(". 黑体")
    assert not looks_like_attr("a b")
    assert not looks_like_attr("说明 文字") and not looks_like_attr("1 2 3")


# ---------------- 校验：白名单与取值 ----------------


def test_each_position_accepts_exactly_its_own_items():
    ok = {
        "heading": "#sec:a .note numbered=false align=center line=1.5x before=6pt after=6pt indent=2 keep_next keep_together",
        "paragraph": ".compact align=both line=20pt before=0pt after=12pt indent=0 keep_next=false keep_together=true",
        "span": 'font=黑体 font_latin="Times New Roman" font_eastasia=宋体 size=12 bold italic underline '
        "color=FF0000 superscript subscript highlight=yellow",
        "image": "#fig:a width=100mm height=50% align=right",
        "equation": "#eq:a sub",
        "caption": "#tab:a",
        "cell": "colspan=2 rowspan=3 align=center valign=top header",
    }
    for position, body in ok.items():
        assert _problems(body, position, variants=DECLARED) == [], position


@pytest.mark.parametrize(
    ("position", "item"),
    [
        ("heading", "style=compact"),  # 段落 / 标题不接受字符键
        ("heading", "bold"),
        ("paragraph", "#x"),  # ID 不能标在段落上
        ("paragraph", "size=12"),
        ("span", "align=center"),
        ("span", "numbered=false"),
        ("image", "float=right"),
        ("image", "bold"),
        ("equation", "width=10mm"),
        ("caption", "bold"),
        ("caption", "align=center"),
        ("cell", "bold"),
        ("cell", "#a"),
    ],
)
def test_item_outside_the_position_whitelist_is_unknown_key(position, item):
    assert _problems(item, position, variants=DECLARED) == [("MD/ATTR-UNKNOWN-KEY", item)]


def test_unknown_key_message_names_the_position_and_lists_what_is_allowed():
    (p,) = validate_attrs(split_attrs("float=right"), "image")
    assert (p.rule_id, p.item) == ("MD/ATTR-UNKNOWN-KEY", "float=right")
    assert p.message == "图片不接受 float=right"
    assert p.expected == "图片可用：#id width height align"


def test_bare_id_on_a_paragraph_is_unknown_key():
    (p,) = validate_attrs(split_attrs("#x"), "paragraph")
    assert (p.rule_id, p.item) == ("MD/ATTR-UNKNOWN-KEY", "#x")
    assert "ID 只能标在标题 / 图片 / 公式 / 题注上" in p.message


@pytest.mark.parametrize(
    ("position", "item"),
    [
        ("span", "size=3"),
        ("span", "size=97"),
        ("span", "size=abc"),
        ("span", "size"),  # 需要值
        ("span", "color=#ff0000"),  # 不带 #
        ("span", "color=red"),
        ("span", "color=ff00"),
        ("span", "highlight=pink"),
        ("span", "bold=yes"),  # 标志只接受 true / false
        ("paragraph", "line=20"),  # 必须带单位
        ("paragraph", "line=1.5"),
        ("paragraph", "line=0.1x"),
        ("paragraph", "line=500pt"),
        ("paragraph", "before=6"),
        ("paragraph", "after=-3pt"),
        ("paragraph", "align=middle"),
        ("paragraph", "indent=-1"),
        ("paragraph", "indent=x"),
        ("image", "align=both"),
        ("cell", "colspan=0"),
        ("cell", "rowspan=-1"),
        ("cell", "colspan=1.5"),
        ("cell", "valign=middle"),
        ("cell", "header=false"),
        ("cell", "header=maybe"),
        ("equation", "sub=maybe"),
        ("heading", "numbered=maybe"),
    ],
)
def test_bad_value_is_reported_with_the_offending_item(position, item):
    assert _problems(item, position) == [("MD/ATTR-BAD-VALUE", item)]


def test_bad_value_messages_say_what_was_expected():
    (p,) = [
        x
        for x in validate_attrs(split_attrs("line=20"), "paragraph")
        if x.rule_id == "MD/ATTR-BAD-VALUE"
    ]
    assert p.message == "line=20：必须带单位：固定值写 20pt，倍数写 1.5x"
    assert p.expected == "20pt（固定值）或 1.5x（倍数），必须带单位"
    (p,) = [
        x
        for x in validate_attrs(split_attrs("header=false"), "cell")
        if x.rule_id == "MD/ATTR-BAD-VALUE"
    ]
    assert p.message == "header=false：不想要表头就不写这一项（只接受 {header} 或 header=true）"


@pytest.mark.parametrize(
    ("position", "body"),
    [
        ("span", "size=4 size=96 size=12.5pt"),
        ("span", "color=0Fa1bC"),
        ("span", "highlight=darkGreen highlight=none"),
        ("paragraph", "line=20pt line=1.5x line=0.5x line=5x"),
        ("paragraph", "before=0pt after=12.5pt"),
        ("paragraph", "indent=0 indent=2 indent=16"),
        ("image", "width=100 width=80% width=600px width=1.5cm"),
        ("cell", "colspan=1 rowspan=999"),
        ("cell", "header header=true"),
        ("heading", "numbered=true"),
    ],
)
def test_good_values_pass(position, body):
    assert _problems(body, position) == []


def test_image_width_and_height_bad_values_report_the_existing_fig_bad_width_rule():
    # 切得净但写错了：width=100 mm 被切成 "width=100" 与裸键 mm —— mm 不在图片白名单里
    assert _problems("width=100 mm", "image") == [("MD/ATTR-UNKNOWN-KEY", "mm")]
    assert _problems("width=abc", "image") == [("STRUCT/FIG-BAD-WIDTH", "width=abc")]
    assert _problems("height=200%", "image") == [("STRUCT/FIG-BAD-WIDTH", "height=200%")]
    assert _problems("height=0", "image") == [("STRUCT/FIG-BAD-WIDTH", "height=0")]
    assert _problems("width", "image") == [("MD/ATTR-BAD-VALUE", "width")]  # 根本没给值
    assert _problems("width=100mm height=50%", "image") == []
    (p,) = [
        x
        for x in validate_attrs(split_attrs("width=abc"), "image")
        if x.rule_id == "STRUCT/FIG-BAD-WIDTH"
    ]
    assert p.message == "图片宽度写法无法识别：'abc'"


def test_unknown_variant_and_variant_kind():
    assert _problems(".note", "heading", variants=DECLARED) == []
    assert _problems(".term", "span", variants=DECLARED) == []
    assert _problems(".note", "heading") == [("MD/ATTR-UNKNOWN-VARIANT", ".note")]  # 什么都没声明
    assert _problems(".kai", "span", variants=DECLARED) == [("MD/ATTR-UNKNOWN-VARIANT", ".kai")]
    assert _problems(".note", "span", variants=DECLARED) == [("MD/ATTR-VARIANT-KIND", ".note")]
    assert _problems(".term", "paragraph", variants=DECLARED) == [("MD/ATTR-VARIANT-KIND", ".term")]
    assert _problems(".term", "heading", variants=DECLARED) == [("MD/ATTR-VARIANT-KIND", ".term")]
    # 不接受变体的位置：声明了也不行，而且只报这一条
    assert _problems(".note", "image", variants=DECLARED) == [("MD/ATTR-UNKNOWN-KEY", ".note")]
    assert _problems(".note", "cell", variants=DECLARED) == [("MD/ATTR-UNKNOWN-KEY", ".note")]
    (p,) = validate_attrs(split_attrs(".note"), "span", variants=DECLARED)
    assert p.message == "变体 .note 是段落类变体，不能用在行内片段上"
    assert p.expected == "行内片段用字符类（character）变体；段落和标题用段落类（paragraph）变体"


def test_known_variants_is_the_single_query_point_for_declared_variants():
    data = {
        "variants": {
            "note": {"kind": "paragraph", "style": "Note", "description": "注释段"},
            "term": {"kind": "character", "style": "Term"},
        }
    }
    assert known_variants(data) == {
        "note": Variant("note", "paragraph", "Note", "注释段"),
        "term": Variant("term", "character", "Term", ""),
    }
    assert known_variants({}) == {}
    # validate_attrs 只认传进来的"已知变体"，不自己去读 profile
    assert _problems(".note", "heading", variants=known_variants(data)) == []


def test_font_unknown_needs_the_template_font_set():
    fonts = {"黑体", "times new roman"}
    assert _problems("font=黑体", "span", fonts=fonts) == []
    assert _problems('font_latin="Times New Roman"', "span", fonts=fonts) == []  # 不分大小写
    assert _problems("font_eastasia=NoSuchFont", "span", fonts=fonts) == [
        ("MD/ATTR-FONT-UNKNOWN", "font_eastasia=NoSuchFont")
    ]
    assert _problems("font=NoSuchFont", "span") == []  # 没有依据（模板读不出来）就不判
    assert _problems("font=NoSuchFont", "span", fonts=set()) == []
    font_problems = validate_attrs(split_attrs("font=NoSuchFont"), "span", fonts=fonts)
    (p,) = [x for x in font_problems if x.rule_id != "MD/ATTR-EXPLICIT"]
    assert p.rule_id == "MD/ATTR-FONT-UNKNOWN" and "NoSuchFont" in p.message
    assert "times new roman" in p.expected and "黑体" in p.expected


def test_explicit_info_lists_format_keys_only():
    def explicit(body, position):
        attrs = split_attrs(body)
        assert attrs is not None
        return [
            (p.rule_id, p.item)
            for p in validate_attrs(attrs, position)
            if p.rule_id == "MD/ATTR-EXPLICIT"
        ]

    assert explicit("align=center", "paragraph") == [("MD/ATTR-EXPLICIT", "align=center")]
    assert explicit("bold font=黑体", "span") == [("MD/ATTR-EXPLICIT", "bold font=黑体")]
    assert explicit("bold=false", "span") == [("MD/ATTR-EXPLICIT", "bold=false")]
    # 分页 / 编号 / 尺寸 / 单元格结构 / 命名变体：不是"显式格式"，不提示
    assert explicit("keep_next keep_together", "paragraph") == []
    assert explicit("numbered=false keep_next", "heading") == []
    assert explicit("width=100mm align=center", "image") == []
    assert explicit("valign=top colspan=2 header", "cell") == []
    assert explicit(".note", "heading") == []


def test_every_problem_carries_rule_message_expected_and_item():
    problems = validate_attrs(split_attrs(".kai float=right size=99"), "span", fonts={"黑体"})
    assert [p.rule_id for p in problems] == [
        "MD/ATTR-UNKNOWN-VARIANT",
        "MD/ATTR-UNKNOWN-KEY",
        "MD/ATTR-BAD-VALUE",
        "MD/ATTR-EXPLICIT",
    ]
    assert all(p.message and p.expected and p.item for p in problems)
    assert [p.item for p in problems] == [".kai", "float=right", "size=99", "size=99"]


def test_whitelist_positions_are_the_seven_from_the_adr():
    assert set(POSITIONS) == {
        "heading",
        "paragraph",
        "span",
        "image",
        "equation",
        "caption",
        "cell",
    }
    assert WHITELIST["heading"].variant_kind == "paragraph"
    assert WHITELIST["paragraph"].variant_kind == "paragraph"
    assert WHITELIST["span"].variant_kind == "character"
    assert all(WHITELIST[p].variant_kind is None for p in ("image", "equation", "caption", "cell"))
    assert {p for p in POSITIONS if WHITELIST[p].allow_id} == {
        "heading",
        "image",
        "equation",
        "caption",
    }


# ---------------- C. 解析 ----------------


def test_span_is_an_inline_node_with_attrs_and_children():
    p = parse_markdown("甲[乙]{.hei}丙\n", file="t.md").blocks[0]
    assert _types(p.children) == ["Text", "Span", "Text"]
    span = p.children[1]
    assert span.attrs.variants == ["hei"] and plain_text(span.children) == "乙"
    assert span.attrs.src == p.src  # 行内 token 没有行号：片段的诊断报所属块


def test_span_nests_and_keeps_text_in_order():
    p = parse_markdown("[外[内]{.hei}继续]{.strong}\n", file="t.md").blocks[0]
    outer = p.children[0]
    assert isinstance(outer, Span) and outer.attrs.variants == ["strong"]
    inner = outer.children[1]
    assert isinstance(inner, Span) and inner.attrs.variants == ["hei"]
    assert plain_text(p.children) == "外内继续"


def test_span_holds_emphasis_math_and_links():
    p = parse_markdown("[**粗**与$x$及[链](https://x.y)]{.hei}\n", file="t.md").blocks[0]
    (span,) = p.children
    assert _types(span.children) == ["Emph", "Text", "Math", "Text", "Link"]
    assert p.attrs is None


def test_link_is_not_a_span_and_trailing_group_belongs_to_the_paragraph():
    p = parse_markdown("[文字](https://x.y){.a}\n", file="t.md").blocks[0]
    assert isinstance(p.children[0], Link) and p.children[0].href == "https://x.y"
    assert _types(p.children) == ["Link"]
    assert p.attrs is not None and p.attrs.variants == ["a"]


def test_xref_and_cite_without_braces_are_untouched():
    p = parse_markdown("见[@fig:a]、[@eq:b@c]、[@T1; @T2]。\n", file="t.md").blocks[0]
    nodes = [n for n in p.children if not isinstance(n, Text)]
    assert _types(nodes) == ["XRef", "XRef", "Cite"]
    assert nodes[1].sub == "c" and nodes[2].keys == ["T1", "T2"]
    assert p.attrs is None


def test_span_wrapping_a_reference_keeps_it_a_reference():
    p = parse_markdown("见[@fig:a]{.hei}与[@T1; @T2]{.hei}。\n", file="t.md").blocks[0]
    first, second = p.children[1], p.children[3]
    assert isinstance(first, Span) and _types(first.children) == ["XRef"]
    assert first.children[0].target == "a"
    assert isinstance(second, Span) and _types(second.children) == ["Cite"]


def test_span_content_is_parsed_within_its_own_brackets():
    """dollarmath 找闭合 $ 时不看边界：片段内容若在同一状态里续着解析，会把后面的公式吞进来。"""
    p = parse_markdown("[$a]{.hei} 与 $b$。\n", file="t.md").blocks[0]
    span = p.children[0]
    assert (
        isinstance(span, Span)
        and _types(span.children) == ["Text"]
        and span.children[0].text == "$a"
    )
    assert isinstance(p.children[2], Math) and p.children[2].latex == "b"
    # 片段里的强调定界符不与外面的配对（与链接文字的边界一致）
    p = parse_markdown("[外**粗]{.hei}体**尾\n", file="t.md").blocks[0]
    assert plain_text(p.children) == "外**粗体**尾" and not any(
        isinstance(n, Emph) for n in iter_inlines([p])
    )


def test_span_with_an_unclean_group_stays_literal_text_and_is_flagged():
    doc = parse_markdown("[文字]{font:黑体}继续\n", file="t.md")
    p = doc.blocks[0]
    assert _types(p.children) == ["Text"]
    assert p.children[0].text == "[文字]{font:黑体}继续" and p.attrs is None
    assert _lex(doc, "MD/ATTR-SUSPECT") == [(1, 5, "{font:黑体}")]


@pytest.mark.parametrize(
    ("src", "expected"),
    [
        ("空集记作 `{}`。\n", "空集记作 {}。"),  # 行内代码里的花括号是内容
        ("模板 {{title}} 原样。\n", "模板 {{title}} 原样。"),  # 双花括号不是属性组
        ("正文 {a, b}。\n", "正文 {a, b}。"),
        (
            "正文 {1 2 3}\n",
            "正文 {1 2 3}",
        ),  # 切不净：哪怕在行末也不算（没有 = : . 的特征，也不提示）
    ],
)
def test_braces_that_are_not_a_clean_group_stay_text(src, expected):
    doc = parse_markdown(src, file="t.md")
    p = doc.blocks[0]
    assert p.attrs is None
    assert not [n for n in iter_inlines([p]) if isinstance(n, Span)]
    assert plain_text(p.children) == expected
    assert not _lex(doc, "MD/ATTR-SUSPECT"), src


def test_para_attrs_at_end_of_the_last_line():
    p = parse_markdown("第一行\n这一段居中。 {align=center}\n", file="t.md").blocks[0]
    assert p.attrs is not None and p.attrs.values == {"align": "center"}
    assert plain_text(p.children) == "第一行 这一段居中。"
    assert p.attrs.src == Src("t.md", 2, 3)  # 组在段落的最后一行
    assert p.src == Src("t.md", 1, 3)


def test_para_attrs_on_its_own_line_right_after_the_paragraph():
    doc = parse_markdown("第一段。\n{align=center}\n", file="t.md")
    (p,) = doc.blocks
    assert p.attrs is not None and p.attrs.values == {"align": "center"}
    assert plain_text(p.children) == "第一段。" and SoftBreak not in _types(p.children)
    assert p.src == Src("t.md", 1, 3) and p.attrs.src == Src("t.md", 2, 3)
    assert not _lex(doc, "MD/UNKNOWN-EXTENSION")  # 被消费掉了：不再是未知扩展


def test_para_attrs_line_must_follow_the_paragraph_directly():
    doc = parse_markdown("第一段。\n\n{align=center}\n", file="t.md")
    assert _types(doc.blocks) == ["Para", "Para"]
    assert doc.blocks[0].attrs is None and doc.blocks[1].attrs is None
    assert doc.blocks[1].children[0].text == "{align=center}"
    assert _lex_lines(doc, "MD/UNKNOWN-EXTENSION") == [3]


def test_standalone_brace_line_is_attrs_only_for_a_paragraph():
    doc = parse_markdown("第一段。\n{keep_next}\n\n## 标题\n{keep_next}\n", file="t.md")
    first, heading, lone = doc.blocks
    assert first.attrs is not None and first.attrs.flags == {"keep_next": True}
    assert isinstance(heading, Heading) and heading.attrs is None
    assert plain_text(heading.children) == "标题"
    assert lone.attrs is None and lone.children[0].text == "{keep_next}"
    assert _lex_lines(doc, "MD/UNKNOWN-EXTENSION") == [5]  # 只有标题后面那一行


def test_unclean_group_on_its_own_line_is_still_an_unknown_extension():
    doc = parse_markdown('第一段。\n{: style="Compact"}\n', file="t.md")
    p = doc.blocks[0]
    assert p.attrs is None and p.children[-1].text == '{: style="Compact"}'
    # 一件事只报一条：整行就是一个（切不净的）花括号组 → 未知扩展（error），不再叠一条 ATTR-SUSPECT
    assert _lex_lines(doc, "MD/UNKNOWN-EXTENSION") == [2]
    assert not _lex(doc, "MD/ATTR-SUSPECT")
    doc = parse_markdown("第一段。\n{.黑 体}\n", file="t.md")
    assert doc.blocks[0].attrs is None and _lex_lines(doc, "MD/UNKNOWN-EXTENSION") == [2]
    assert not _lex(doc, "MD/ATTR-SUSPECT")


def test_suspect_groups_in_cells_and_whole_line_groups():
    doc = parse_markdown("| a |\n|---|\n| {colspan:2} 文字 |\n", file="t.md")
    assert _lex(doc, "MD/ATTR-SUSPECT") == [(3, 3, "{colspan:2}")]
    doc = parse_markdown("| a |\n|---|\n| {说明 文字} |\n", file="t.md")  # 不带特征：只是文字
    assert not _lex(doc, "MD/ATTR-SUSPECT")


def test_para_attrs_in_list_items_and_quotes():
    doc = parse_markdown("- 列表项 {keep_next}\n\n> 引用 {align=center}\n", file="t.md")
    lst, quote = doc.blocks
    assert isinstance(lst, ListBlock) and lst.items[0][0].attrs.flags == {"keep_next": True}
    assert plain_text(lst.items[0][0].children) == "列表项"
    assert isinstance(quote, Quote) and quote.items[0].attrs.values == {"align": "center"}


def test_span_eats_its_group_and_the_next_one_is_the_paragraphs():
    p = parse_markdown("正文 [甲]{.hei}{.compact}\n", file="t.md").blocks[0]
    span = p.children[1]
    assert isinstance(span, Span) and span.attrs.variants == ["hei"]
    assert p.attrs is not None and p.attrs.variants == ["compact"]
    p2 = parse_markdown("正文 [甲]{.hei} {.compact}\n", file="t.md").blocks[0]
    assert p2.children[1].attrs.variants == ["hei"] and p2.attrs.variants == ["compact"]


def test_detached_caption_line_keeps_its_braces_for_the_caption_rule():
    """`: 题注 {#tab:x}` 写在空行之后是写错位置的表题（STRUCT/CAPTION-DETACHED）；别把 {#tab:x} 当成段落属性摘走。"""
    src = "| a |\n|---|\n| 1 |\n\n: 题注 {#tab:x}\n"
    doc = parse_markdown(src, file="t.md")
    lone = doc.blocks[1]
    assert lone.attrs is None and plain_text(lone.children) == ": 题注 {#tab:x}"
    assert "STRUCT/CAPTION-DETACHED" in _hits(src)
    assert "MD/ATTR-UNKNOWN-KEY" not in _hits(src)


def test_heading_full_attribute_syntax_with_id_synced():
    h = parse_markdown("## 标题 {#sec:h2 .note numbered=false}\n", file="t.md").blocks[0]
    assert isinstance(h, Heading)
    assert h.id == "sec:h2"  # 既有消费方读的就是它
    assert h.attrs is not None
    assert (
        h.attrs.id == "sec:h2"
        and h.attrs.variants == ["note"]
        and h.attrs.flags == {"numbered": False}
    )
    assert plain_text(h.children) == "标题" and h.attrs.src == h.src


def test_heading_with_an_unclean_group_reports_and_keeps_the_text():
    doc = parse_markdown("## 标题 {sec:h2}\n", file="t.md")
    h = doc.blocks[0]
    assert isinstance(h, Heading) and h.id is None and h.attrs is None
    assert plain_text(h.children) == "标题 {sec:h2}"
    assert _lex(doc, "MD/ATTR-SUSPECT") == [(1, 7, "{sec:h2}")]


def test_cell_leading_attributes():
    src = "| 序号 | 测量值 |\n|:---|:---:|\n| {colspan=2 valign=top} 文字 | 1 |\n"
    t = parse_markdown(src, file="t.md").blocks[0]
    assert isinstance(t, Table)
    cell = t.rows[0][0]
    assert cell.attrs is not None and cell.attrs.values == {"colspan": "2", "valign": "top"}
    assert plain_text(cell.children) == "文字" and cell.attrs.src == Src("t.md", 3, 4)
    assert t.rows[0][1].attrs is None and plain_text(t.rows[0][1].children) == "1"
    assert t.header[0][0].attrs is None
    assert len(t.header[0]) == 2 and len(t.rows[0]) == 2


def test_cell_without_attributes_and_unclean_cell_braces():
    t = parse_markdown("| a |\n|---|\n| {说明 文字} |\n| 普通格 |\n", file="t.md").blocks[0]
    assert t.rows[0][0].attrs is None and plain_text(t.rows[0][0].children) == "{说明 文字}"
    assert t.rows[1][0].attrs is None and plain_text(t.rows[1][0].children) == "普通格"


def test_cell_attrs_are_cut_from_raw_content_so_markup_after_them_survives():
    t = parse_markdown("| a |\n|---|\n| {valign=top} **粗** 与 $x$ |\n", file="t.md").blocks[0]
    assert _types(t.rows[0][0].children) == ["Emph", "Text", "Math"]
    assert t.rows[0][0].attrs.values == {"valign": "top"}


def test_image_takes_only_the_group_right_after_it():
    f = parse_markdown("![题](a.png){#fig:a width=3cm align=right}\n", file="t.md").blocks[0]
    assert isinstance(f, Figure)
    assert f.id == "fig:a" and f.width == "3cm" and f.align == "right" and f.height is None
    assert f.attrs is not None and f.attrs.values == {"width": "3cm", "align": "right"}
    assert f.attrs.src == f.src


def test_image_with_an_unclean_group_is_no_longer_a_figure_paragraph():
    p = parse_markdown("![题](a.png){说明 文字}\n", file="t.md").blocks[0]
    assert isinstance(p, Para) and p.attrs is None
    assert [n.kind for n in p.children if isinstance(n, Raw)] == ["inline_image"]
    assert (
        isinstance(p.children[-1], Text) and p.children[-1].text == "{说明 文字}"
    )  # 不再被静默丢弃


def test_figure_group_subfigure_attrs_and_caption_attrs():
    g = parse_markdown(
        "![a](x.png){width=5cm}\n![b](y.png)\n: 题注 {#fig:x}\n", file="t.md"
    ).blocks[0]
    assert isinstance(g, FigureGroup)
    assert g.items[0].width == "5cm" and g.items[0].attrs is not None
    assert g.items[1].attrs is None and g.items[1].width is None
    assert g.caption_attrs is not None and g.caption_attrs.id == "fig:x" and g.id == "fig:x"
    assert g.caption_attrs.src == Src("t.md", 3, 4)


def test_table_caption_attrs():
    t = parse_markdown("| a |\n|---|\n| 1 |\n: 题注 {#tab:x}\n", file="t.md").blocks[0]
    assert t.caption_attrs is not None and t.caption_attrs.id == "tab:x" and t.id == "tab:x"
    assert t.caption_attrs.src == t.caption_src == Src("t.md", 4, 5)
    assert plain_text(t.caption) == "题注"


def test_equation_attrs_and_unclean_group_is_flagged():
    e = parse_markdown("$$ E $$ {#eq:a sub}\n", file="t.md").blocks[0]
    assert e.id == "eq:a" and e.sub is True
    assert e.attrs is not None and e.attrs.flags == {"sub": True} and e.attrs.src == e.src
    doc = parse_markdown("$$\nE\n$$ {bad!}\n", file="t.md")
    e = doc.blocks[0]
    assert e.id is None and e.sub is False and e.attrs is None and e.latex == "E"
    assert _lex(doc, "MD/ATTR-SUSPECT") == [(3, 1, "{bad!}")]


def test_plain_text_and_inline_iters_pass_through_spans():
    src = "# 标题 [x]{.hei}\n\n甲[乙**粗**[@fig:a]]{.hei}丙[@T1]\n\n| a |\n|---|\n| [格]{.hei} |\n"
    doc = parse_markdown(src, file="t.md")
    h, p, t = doc.blocks
    assert plain_text(h.children) == "标题 x"
    assert plain_text(p.children) == "甲乙粗丙"
    assert plain_text(t.rows[0][0].children) == "格"
    inl = iter_inlines(doc.blocks)
    assert [n.text for n in inl if isinstance(n, Text)] == [
        "标题 ",
        "x",
        "甲",
        "乙",
        "粗",
        "丙",
        "a",  # 表头格
        "格",
    ]
    assert _types(n for n in inl if not isinstance(n, Text)) == ["XRef", "Cite"]
    with_src = {id(n): s for n, s in iter_inlines_with_block(doc.blocks)}
    xref = next(n for n in inl if isinstance(n, XRef))
    assert with_src[id(xref)] == p.src
    # 对照：不写片段时，同样的文字与引用一字不差（片段不改变文字与引用，只多包一层节点）
    flat = parse_markdown(
        "# 标题 x\n\n甲乙**粗**[@fig:a]丙[@T1]\n\n| a |\n|---|\n| 格 |\n", file="t.md"
    )
    assert plain_text(flat.blocks[1].children) == "甲乙粗丙"
    assert _types(n for n in iter_inlines(flat.blocks) if not isinstance(n, Text)) == [
        "XRef",
        "Cite",
    ]
    assert not [n for n in iter_inlines(flat.blocks) if isinstance(n, Span)]


# ---------------- D. 诊断：lint ----------------


def test_lint_reports_the_two_formerly_silent_spellings():
    src = "# 概述 {#sec:a}\n\n这一段想换行距。 {style=compact}\n\n一段宋体里换几个字[黑体字]{.kai}继续。\n"
    got = sorted((d.rule_id, d.location.line, d.severity) for d in _attr_diags(src))
    assert got == [
        ("MD/ATTR-UNKNOWN-KEY", 3, Severity.ERROR),
        ("MD/ATTR-UNKNOWN-VARIANT", 5, Severity.ERROR),
    ]
    (d,) = [d for d in _attr_diags(src) if d.rule_id == "MD/ATTR-UNKNOWN-KEY"]
    assert d.message == "段落不接受 style=compact"
    assert (
        d.expected
        == "段落可用：.变体名（段落类） align line before after indent keep_next keep_together"
    )
    assert d.context == "style=compact" and d.location.file == "t.md"
    assert d.fixable is False


def test_lint_attr_suspect_positions_and_masks():
    src = (
        "# 概述 {#sec:a}\n\n这一段想换行距。 {style:compact}\n\n中间[文字]{font:黑体}文字。\n\n"
        "行末是代码 `{a: b}`\n\n行末是公式 $x[i]{j:1}$\n\n集合 {1, 2} 结尾。\n"
    )
    suspect = [d for d in _attr_diags(src) if d.rule_id == "MD/ATTR-SUSPECT"]
    got = [(d.location.line, d.location.col, d.context, d.severity) for d in suspect]
    assert got == [(3, 10, "{style:compact}", Severity.WARN), (5, 7, "{font:黑体}", Severity.WARN)]
    assert "键值用 = 不用 :" in (suspect[0].suggestion or "")

    def suspect_count(line: str) -> int:
        return len([d for d in _attr_diags(line + "\n") if d.rule_id == "MD/ATTR-SUSPECT"])

    # 对照：同样的花括号不在代码 / 公式里就会被报（证明上面两行没报是因为掩码，而不是条件根本不成立）
    assert suspect_count("行末是文字 {a: b}") == 1
    assert suspect_count("行末是文字 x[i]{j:1}") == 1
    assert suspect_count("行末是文字 {a b}") == 0  # 不带特征：只是文字


def test_lint_bad_value_and_explicit_levels():
    src = "# 概述 {#sec:a}\n\n这里[小字]{size=200}，那里[粗字]{bold}。\n"
    got = sorted((d.rule_id, d.severity, d.context) for d in _attr_diags(src))
    assert got == [
        ("MD/ATTR-BAD-VALUE", Severity.ERROR, "size=200"),
        ("MD/ATTR-EXPLICIT", Severity.INFO, "bold"),
        ("MD/ATTR-EXPLICIT", Severity.INFO, "size=200"),
    ]


def test_lint_image_unknown_key_and_bad_width():
    src = "# 概述 {#sec:a}\n\n![图](a.png){float=right}\n\n![图](b.png){#fig:b width=abc}\n"
    got = sorted((d.rule_id, d.location.line, d.context) for d in _attr_diags(src))
    assert got == [("MD/ATTR-UNKNOWN-KEY", 3, "float=right")]
    (w,) = [d for d in _diags(src) if d.rule_id == "STRUCT/FIG-BAD-WIDTH"]
    assert w.location.line == 5 and w.severity == Severity.ERROR and "'abc'" in w.message


def test_lint_cell_caption_and_equation_positions_report_their_own_lines():
    src = "# 概述 {#sec:a}\n\n| a |\n|---|\n| {bold} 格 |\n: 题 {#tab:x bold}\n\n$$ E $$ {sub=maybe}\n"
    got = sorted((d.rule_id, d.location.line, d.context) for d in _attr_diags(src))
    assert got == [
        ("MD/ATTR-BAD-VALUE", 8, "sub=maybe"),
        ("MD/ATTR-UNKNOWN-KEY", 5, "bold"),
        ("MD/ATTR-UNKNOWN-KEY", 6, "bold"),
    ]


def test_lint_heading_with_character_key_is_unknown_key():
    got = [
        (d.rule_id, d.location.line, d.context)
        for d in _attr_diags("# 概述 {#sec:a}\n\n## 小节 {#sec:b bold}\n")
    ]
    assert got == [("MD/ATTR-UNKNOWN-KEY", 3, "bold")]


def test_lint_variant_kind_needs_declared_variants():
    profile = _variants_profile()
    bad_span = "# 概述 {#sec:a}\n\n这句话里的[强调文字]{.note}用了段落类变体。\n"
    (d,) = _attr_diags(bad_span, profile)
    assert (d.rule_id, d.location.line, d.severity) == ("MD/ATTR-VARIANT-KIND", 3, Severity.ERROR)
    assert "字符类" in d.expected and "段落类" in d.message
    bad_para = "# 概述 {#sec:a}\n\n正文。\n{.term}\n"
    (d,) = _attr_diags(bad_para, profile)
    assert (d.rule_id, d.location.line) == ("MD/ATTR-VARIANT-KIND", 4)
    # 种类对上就不报（命名变体也不触发 EXPLICIT）
    good = "# 概述 {#sec:a}\n\n## 小节 {#sec:b .note}\n\n正文 [术语]{.term}。\n{.compact}\n"
    assert _attr_diags(good, profile) == []
    # 内置 profile 什么变体都没声明：同一个 .note 报的是"未声明"而不是"种类不符"
    (d,) = _attr_diags(bad_span)
    assert d.rule_id == "MD/ATTR-UNKNOWN-VARIANT"


def test_lint_font_unknown_uses_the_template_font_set(tmp_path):
    root = init_project(tmp_path, title="字体")
    proj = load_project(root, Collector())
    assert "黑体" in project_fonts(proj)  # 前提：模板里登记过这个字体（否则下面的"不报"是假绿）
    part = next(p for p in proj.manifest.parts if p.role == "body")
    (root / part.source).write_text(
        "# 概述 {#sec:a}\n\n这里换成[黑体]{font=黑体}，那里换成[别的]{font=NoSuchFontXyz}。\n",
        encoding="utf-8",
        newline="\n",
    )
    c = Collector()
    run_lint(proj, c)
    got = [
        (d.severity, d.location.file, d.location.line, d.context)
        for d in c.items
        if d.rule_id == "MD/ATTR-FONT-UNKNOWN"
    ]
    assert got == [(Severity.WARN, part.source, 3, "font=NoSuchFontXyz")]


def test_variant_kind_fixture_hits_with_declared_variants():
    """test_lint 的通用循环用的最小替身没有声明变体；这条反样要在声明了 [variants] 的 profile 下才命中自己的规则。"""
    src = (FIX / "invalid" / "MD.ATTR-VARIANT-KIND.md").read_text(encoding="utf-8")
    got = [(d.rule_id, d.location.line, d.context) for d in _attr_diags(src, _variants_profile())]
    assert got == [("MD/ATTR-VARIANT-KIND", 5, ".note")]


def test_font_unknown_fixture_hits_with_a_real_template(tmp_path):
    """同上：字体是否"已知"要以基准模板的字体集合为依据，最小替身没有模板。"""
    root = init_project(tmp_path, title="字体反样")
    proj = load_project(root, Collector())
    part = next(p for p in proj.manifest.parts if p.role == "body")
    fixture = (FIX / "invalid" / "MD.ATTR-FONT-UNKNOWN.md").read_text(encoding="utf-8")
    (root / part.source).write_text(fixture, encoding="utf-8", newline="\n")
    c = Collector()
    run_lint(proj, c)
    got = [
        (d.rule_id, d.location.file, d.location.line, d.context, d.severity)
        for d in c.items
        if d.rule_id.startswith("MD/ATTR")
    ]
    assert sorted(got) == sorted(
        [
            ("MD/ATTR-FONT-UNKNOWN", part.source, 3, "font=NoSuchFontXyz", Severity.WARN),
            ("MD/ATTR-EXPLICIT", part.source, 3, "font=NoSuchFontXyz", Severity.INFO),
        ]
    )


def test_lint_respects_rule_levels_for_attrs():
    proj = _Project(_profile())
    proj.rules = resolve_rules(
        proj.profile,
        {"MD/ATTR-UNKNOWN-KEY": {"level": "off"}, "MD/ATTR-EXPLICIT": {"level": "warn"}},
        None,
        Collector(),
    )
    c = Collector()
    run_lint(
        proj,
        c,
        parts=[
            (
                _Part(),
                parse_markdown(
                    "# 概述 {#sec:a}\n\n这一段想换行距。 {style=compact}\n\n[粗]{bold}\n",
                    file="t.md",
                ),
            )
        ],
    )
    got = sorted((d.rule_id, d.severity) for d in c.items if d.rule_id.startswith("MD/ATTR"))
    assert got == [("MD/ATTR-EXPLICIT", Severity.WARN)]


def test_attrs_line_is_not_counted_as_a_wrapped_line():
    assert _hits("# 概述 {#sec:a}\n\n第一段。\n{keep_next}\n") == []
    assert _hits("# 概述 {#sec:a}\n\n第一段。 {keep_next}\n") == []
    # 对照：真正的两行段落仍然报（证明上一条不是因为 HARD-WRAP 根本没跑）
    assert "TEXT/HARD-WRAP" in _hits("# 概述 {#sec:a}\n\n第一行文字\n第二行文字。\n")
    # 独占一行的属性不算正文行：两行正文 + 一行属性 = 跨 2 行（不是 3 行），单行正文 + 属性不报
    (d,) = [
        d
        for d in _diags("# 概述 {#sec:a}\n\n第一行文字\n第二行文字。\n{keep_next}\n")
        if d.rule_id == "TEXT/HARD-WRAP"
    ]
    assert "跨 2 行" in d.message
    assert not [
        d
        for d in _diags("# 概述 {#sec:a}\n\n第一行文字\n{keep_next}\n")
        if d.rule_id == "TEXT/HARD-WRAP"
    ]
    # 段落自己的行才算：单行段落后面直接跟表格 / 列表 / 标题（它们能打断段落），不被多切进来一行
    # （旧稿反样曾因此被误报）。图片行是段落的延续，两行确实是一个两行段落，不在此列。
    for tail in ("| a |\n|---|\n| 1 |\n", "- 项\n", "## 标题\n"):
        src = "# 概述 {#sec:a}\n\n单行段落。\n" + tail
        assert not [d for d in _diags(src) if d.rule_id == "TEXT/HARD-WRAP"], tail


def test_text_rules_reach_text_inside_spans():
    """片段里的文字就是正文：手写显示号、直引号这些规则要能查到它。"""
    hits = _hits('# 概述 {#sec:a}\n\n他说[如图3.1所示]{.hei}，然后["引号"]{.hei}。\n')
    assert "XREF/LITERAL-REF" in hits and "TEXT/QUOTE-STRAIGHT" in hits
    assert "XREF/LITERAL-REF" in _hits("# 概述 {#sec:a}\n\n他说如图3.1所示。\n")  # 对照


def test_every_attr_diagnostic_has_file_and_line():
    noline = []
    for p in sorted((FIX / "invalid").glob("*.md")) + sorted((FIX / "valid").glob("*.md")):
        if p.name == "README.md":
            continue
        for profile in (_profile(), _variants_profile()):
            for d in _diags(p.read_text(encoding="utf-8"), profile):
                if d.rule_id in ATTR_RULES:
                    loc = d.location
                    if loc is None or loc.file != "t.md" or not loc.line:
                        noline.append((p.name, d.rule_id, str(loc)))
    assert not noline, noline


# ---------------- D. 诊断：build ----------------


@pytest.fixture
def env(tmp_path):
    root = init_project(tmp_path, title="属性")
    proj = load_project(root, Collector())
    assert proj is not None
    part = next(p for p in proj.manifest.parts if p.role == "body")
    return proj, root, part


def _write_body(root, part, md: str) -> None:
    (root / part.source).write_text(md, encoding="utf-8", newline="\n")


def test_build_reports_attr_errors_and_writes_nothing(env):
    proj, root, part = env
    _write_body(root, part, "# 概述 {#sec:a}\n\n这一段想换行距。 {style=compact}\n\n[字]{.kai}\n")
    out = root / "build" / "attrs.docx"
    c = Collector()
    res = build_project(proj, out_docx=out, collector=c)
    got = sorted(
        (d.rule_id, d.location.line, d.severity) for d in c.items if d.rule_id.startswith("MD/ATTR")
    )
    assert got == [
        ("MD/ATTR-UNKNOWN-KEY", 3, Severity.ERROR),
        ("MD/ATTR-UNKNOWN-VARIANT", 5, Severity.ERROR),
    ]
    assert res.docx_path is None and not out.exists()


def test_build_reports_attr_suspect_with_location(env):
    proj, root, part = env
    _write_body(root, part, "# 概述 {#sec:a}\n\n这一段想换行距。 {style:compact}\n")
    c = Collector()
    res = build_project(proj, out_docx=root / "build" / "suspect.docx", collector=c)
    (d,) = [d for d in c.items if d.rule_id == "MD/ATTR-SUSPECT"]
    assert (d.location.file, d.location.line, d.location.col, d.severity) == (
        part.source,
        3,
        10,
        Severity.WARN,
    )
    assert res.docx_path is not None  # warn 不拦构建


def test_build_with_attr_error_keeps_the_previous_artifact(env):
    _proj, root, part = env
    _write_body(root, part, "# 概述 {#sec:a}\n\n正文 [粗]{bold}。\n{align=center}\n")
    assert _run(["-C", str(root), "build"]) == 0
    docx = next((root / "build").glob("*.docx"))
    good = docx.read_bytes()
    _write_body(root, part, "# 概述 {#sec:a}\n\n这一段想换行距。 {style=compact}\n")
    assert _run(["-C", str(root), "build"]) == 1
    assert docx.read_bytes() == good, "上一次的有效产物被覆盖了（H9）"
    assert not list((root / "build").glob("*.tmp*"))


def test_build_renders_spans_and_attr_cells_as_plain_children(env):
    """本任务只求构建不坏：片段按子节点渲染、不加格式；单元格用 Cell.children；段落 / 标题属性先不应用。"""
    import docx

    proj, root, part = env
    _write_body(
        root,
        part,
        "# 概述 {#sec:a}\n\n## 小节 {#sec:b numbered=false}\n\n"
        "一段宋体里换几个字[**黑体字**]{bold}继续，外[内]{italic}层。\n{align=center}\n\n"
        "| 甲 | 乙 |\n|---|---|\n| {colspan=2 header} **粗**格 | 1 |\n: 表题 {#tab:x}\n",
    )
    c = Collector()
    res = build_project(proj, out_docx=root / "build" / "span.docx", collector=c)
    assert res.docx_path is not None
    assert not [d.format_text() for d in c.items if d.severity == Severity.ERROR]
    d = docx.Document(str(res.docx_path))
    texts = [p.text for p in d.paragraphs]
    assert "一段宋体里换几个字黑体字继续，外内层。" in texts
    heading = next(p for p in d.paragraphs if p.text.endswith("小节"))
    assert "{" not in heading.text and "}" not in heading.text
    mine = next(t for t in d.tables if t.rows[0].cells[0].text == "甲")  # 附录部件里还有别的表
    assert [cell.text for row in mine.rows for cell in row.cells] == [
        "甲",
        "乙",
        "粗格",
        "1",
    ]
    body = "\n".join(p.text for p in d.paragraphs) + "".join(
        cell.text for t in d.tables for row in t.rows for cell in row.cells
    )
    for marker in (
        "{bold}",
        "{italic}",
        "{align=center}",
        "{colspan=2 header}",
        "{numbered=false}",
    ):
        assert marker not in body, marker  # 属性语法不进产物


def test_build_raw_inline_diagnostic_carries_the_block_location(env):
    proj, root, part = env
    _write_body(root, part, "# 概述 {#sec:a}\n\n正文<b>粗</b>文字。\n")
    c = Collector()
    build_project(proj, out_docx=root / "build" / "raw.docx", collector=c)
    raw = [d for d in c.items if d.rule_id == "MD/RAW-HTML"]
    assert len(raw) == 2  # <b> 与 </b> 各一个 Raw 节点
    for d in raw:
        assert d.location is not None
        assert (d.location.file, d.location.line) == (part.source, 3)
        assert str(d.location) != "<no location>"


def test_verify_build_reports_each_attr_diagnostic_once(env, capsys):
    _proj, root, part = env
    _write_body(root, part, "# 概述 {#sec:a}\n\n这一段想换行距。 {style=compact}\n\n[字]{bold}\n")
    _run(["-C", str(root), "verify", "--build", "--levels", "source,docx"])
    out = capsys.readouterr().out
    for needle in ("MD/ATTR-UNKNOWN-KEY", "MD/ATTR-EXPLICIT"):
        assert out.count(needle) == 1, f"{needle} 出现 {out.count(needle)} 次\n{out}"


def test_build_respects_rule_levels_for_attrs(env):
    """lint 放过的 build 不拦：同一条规则在两边的级别都按项目决议走。"""
    _proj, root, part = env
    manifest = root / "document.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8")
        + '\n[overrides.rules."MD/ATTR-UNKNOWN-KEY"]\nlevel = "warn"\n',
        encoding="utf-8",
        newline="\n",
    )
    proj = load_project(root, Collector())
    assert proj.rules["MD/ATTR-UNKNOWN-KEY"].level.value == "warn"
    _write_body(root, part, "# 概述 {#sec:a}\n\n这一段想换行距。 {style=compact}\n")
    assert _run(["-C", str(root), "lint", "--strict"]) == 1
    c = Collector()
    res = build_project(proj, out_docx=root / "build" / "lvl.docx", collector=c)
    (d,) = [d for d in c.items if d.rule_id == "MD/ATTR-UNKNOWN-KEY"]
    assert d.severity == Severity.WARN and res.docx_path is not None


# ---------------- 登记与 profile schema ----------------


def test_attr_rules_are_registered_active_and_not_fixable():
    defaults = {
        "MD/ATTR-UNKNOWN-KEY": Severity.ERROR,
        "MD/ATTR-BAD-VALUE": Severity.ERROR,
        "MD/ATTR-UNKNOWN-VARIANT": Severity.ERROR,
        "MD/ATTR-VARIANT-KIND": Severity.ERROR,
        "MD/ATTR-FONT-UNKNOWN": Severity.WARN,
        "MD/ATTR-EXPLICIT": Severity.INFO,
        "MD/ATTR-SUSPECT": Severity.WARN,
    }
    assert set(defaults) == set(ATTR_RULES)
    for rid, default in defaults.items():
        assert rid in REGISTRY, rid
        assert REGISTRY[rid].default == default and REGISTRY[rid].fixable is False
        assert rules_builtin.STATUS[rid] == "active"


def test_profile_schema_accepts_variants_and_rejects_malformed_ones():
    base = {"schema_version": 1, "profile": {"id": "x", "version": "1", "title": "t"}}
    good = {"note": {"kind": "paragraph", "style": "Note", "description": "注释段"}}
    assert PROFILE_SCHEMA.validate({**base, "variants": good}) == []
    assert PROFILE_SCHEMA.validate({**base, "variants": {}}) == []

    def paths(variants):
        return [i.path for i in PROFILE_SCHEMA.validate({**base, "variants": variants})]

    assert paths({"note": {"kind": "block", "style": "N"}}) == ['variants."note".kind']
    assert paths({"note": {"style": "N"}}) == ['variants."note".kind']
    assert paths({"note": {"kind": "paragraph"}}) == ['variants."note".style']
    assert paths({"note": {"kind": "paragraph", "style": "N", "colour": "x"}}) == [
        'variants."note".colour'
    ]
    assert paths({"with space": {"kind": "paragraph", "style": "N"}}) == ["variants.with space"]
    assert paths({"黑体": {"kind": "character", "style": "X"}}) == []  # 中文变体名合法
    assert "variants" in PROFILE_SCHEMA.to_json_schema()["properties"]


def test_valid_attr_fixtures_lint_clean():
    """金样：属性语法的每个位置都写对了，就没有 error；显式键只给 info。"""
    for name in ("attrs-syntax.md", "full-syntax.md"):
        c = Collector()
        run_lint(
            _Project(_profile()),
            c,
            parts=[
                (
                    _Part(),
                    parse_markdown((FIX / "valid" / name).read_text(encoding="utf-8"), file="t.md"),
                )
            ],  # type: ignore[arg-type]
        )
        errors = [d.format_text() for d in c.items if d.severity == Severity.ERROR]
        assert not errors, (name, errors)
    c = Collector()
    src = (FIX / "valid" / "attrs-syntax.md").read_text(encoding="utf-8")
    run_lint(_Project(_profile()), c, parts=[(_Part(), parse_markdown(src, file="t.md"))])  # type: ignore[arg-type]
    assert {d.rule_id for d in c.items if d.rule_id.startswith("MD/ATTR")} == {"MD/ATTR-EXPLICIT"}
    doc = parse_markdown(src, file="t.md")
    assert not _lex_lines(doc, "MD/UNKNOWN-EXTENSION") and not _lex_lines(doc, "MD/ATTR-SUSPECT")
    # 金样真的用到了每个位置（否则"没有 error"是空话）
    h, p_intro, p_ref, p_both, p_line, p_own, p_multi, h2, p_ref2, table, fig, eq, braces = (
        doc.blocks
    )
    assert isinstance(h, Heading) and h.id == "sec:attrs" and h.attrs is not None
    assert p_intro.attrs is None
    top = [s for s in p_intro.children if isinstance(s, Span)]
    assert len(top) == 2 and [s.attrs.flags for s in top] == [{"bold": True}, {"bold": True}]
    assert len(iter_spans(top[1].children)) == 1
    assert iter_spans(top[1].children)[0].attrs.flags == {"italic": True}
    # 片段里的引用仍是引用；链接与片段外的引用不受影响（iter_inlines 把链接文字摊平、不输出 Link 本身）
    assert p_ref.attrs is None
    assert _types(n for n in iter_inlines([p_ref]) if not isinstance(n, Text)) == ["XRef", "XRef"]
    (link,) = [n for n in p_ref.children if isinstance(n, Link)]
    assert link.href == "https://example.com" and plain_text(link.children) == "链接文字"
    (wrapped,) = [s for s in p_ref.children if isinstance(s, Span)]
    assert _types(wrapped.children) == ["XRef"] and wrapped.attrs.flags == {"bold": True}
    assert p_ref2.attrs is None
    assert [(n.kind, n.target) for n in iter_inlines([p_ref2]) if isinstance(n, XRef)] == [
        ("tab", "attrs"),
        ("eq", "attrs"),
    ]
    assert p_both.attrs is not None and p_both.attrs.flags == {"keep_next": True}
    assert p_both.attrs.src.line_start == 7  # 组所在的那一行
    assert [s.attrs.flags for s in p_both.children if isinstance(s, Span)] == [{"bold": True}]
    assert plain_text(p_both.children).endswith("见甲")
    assert (
        p_line.attrs is not None
        and p_line.attrs.flags == {"keep_next": True}
        and p_line.src.line_start == 9
    )
    assert p_own.attrs is not None and p_own.attrs.values == {"align": "center"}
    assert p_own.src == Src("t.md", 11, 13) and p_own.attrs.src == Src(
        "t.md", 12, 13
    )  # 独占第 12 行
    assert plain_text(p_own.children) == "或者紧跟着另起一行（中间不能有空行）："
    assert p_multi.attrs is not None and p_multi.attrs.values == {"indent": "2"}
    assert p_multi.src == Src("t.md", 14, 16) and p_multi.attrs.src == Src("t.md", 15, 16)
    assert h2.attrs is not None and h2.id == "sec:attrs-heading"
    assert h2.attrs.flags == {"numbered": False}
    assert isinstance(table, Table) and table.id == "tab:attrs"
    assert table.rows[0][0].attrs.values == {"colspan": "2"} and table.rows[1][0].attrs.flags == {
        "header": True
    }
    assert (
        isinstance(fig, Figure)
        and fig.id == "fig:attrs"
        and fig.width == "80mm"
        and fig.align == "center"
    )
    assert isinstance(eq, Equation) and eq.id == "eq:attrs"
    # 正文里合法的花括号原样保留：{}、`{"a": 1}`、{{title}}（共 4 个左花括号），没有一个是属性
    assert braces.attrs is None and plain_text(braces.children).count("{") == 4
    assert _types(braces.children) == ["Text", "Code", "Text", "Code", "Text"]
