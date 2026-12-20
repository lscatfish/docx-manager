"""编号引擎测试：显示号、附录、子式、交叉引用解析、重复 ID。"""

from __future__ import annotations

import importlib.resources
import tomllib

from docxmgr.config.profile import Profile
from docxmgr.diagnostics import Collector
from docxmgr.md.model import Equation, Figure, FigureGroup, Heading, Table
from docxmgr.md.numbering import number_project, xref_text
from docxmgr.md.parser import parse_markdown


class _Part:
    def __init__(self, role, id=None, label=None):
        self.role, self.id, self.label = role, id, label


def _profile(name="zh-technical-report") -> Profile:
    text = (
        importlib.resources.files("docxmgr.data.profiles")
        .joinpath(f"{name}.toml")
        .read_text(encoding="utf-8")
    )
    return Profile(path=None, name=name, data=tomllib.loads(text), chain=[name])


def _number(parts_src: list[tuple[_Part, str]], profile=None):
    profile = profile or _profile()
    parts = [(p, parse_markdown(src, file=f"{p.id or p.role}.md")) for p, src in parts_src]
    c = Collector()
    res = number_project(parts, profile, c)
    return parts, res, c


CH1 = """# 概述 {#sec:overview}

![系统](a.svg){#fig:arch}

| a |
|---|
| 1 |
: 数据 {#tab:data}

$$
y = kx
$$ {#eq:line}

## 对象 {#sec:object}

### 细节 {#sec:detail}
"""

CH2 = """# 方法 {#sec:method}

![系统](b.svg){#fig:arch2}

$$
u = 1, \\
v = 2
$$ {#eq:stream sub}

见[@fig:arch]、[@tab:data]、[@eq:line]、[@sec:object]、[@eq:stream@b]、[@fig:nothere]、[@foo:bar]。
"""

APP = """# 记录 {#app:records}

| a |
|---|
| 1 |
: 记录表 {#tab:records}

$$
z = 1
$$ {#eq:app-eq}

## 子节 {#app:sub}
"""


def test_chapter_figures_tables_equations_number_per_chapter():
    parts, res, c = _number([(_Part("body", "ch1"), CH1), (_Part("body", "ch2"), CH2)])
    # CH2 故意含坏引用；本测试只看编号
    assert sorted(d.rule_id for d in c.items) == ["XREF/UNKNOWN-KIND", "XREF/UNRESOLVED"]
    h = {b.id: b for b in parts[0][1].blocks if isinstance(b, Heading)}
    assert (
        h["sec:overview"].number == "1"
        and h["sec:object"].number == "1.1"
        and h["sec:detail"].number == "1.1.1"
    )
    assert h["sec:overview"].label == "1  " and h["sec:object"].label == "1.1 "
    f1 = parts[0][1].blocks[1]
    assert isinstance(f1, Figure) and f1.label == "图1.1" and f1.number == "1.1"
    t1 = parts[0][1].blocks[2]
    assert isinstance(t1, Table) and t1.label == "表1.1"
    e1 = parts[0][1].blocks[3]
    assert isinstance(e1, Equation) and e1.label == "（1.1）"
    h2 = {b.id: b for b in parts[1][1].blocks if isinstance(b, Heading)}
    assert h2["sec:method"].number == "2" and h2["sec:method"].label == "2  "
    f2 = parts[1][1].blocks[1]
    assert f2.label == "图2.1", "图计数按章重置"
    assert res.chapter_count == 2


def test_sub_equations_get_letters():
    parts, res, _c = _number([(_Part("body", "ch1"), CH2)])
    e = next(b for b in parts[0][1].blocks if isinstance(b, Equation))
    assert e.number == ["1.1a", "1.1b"] and e.label == ["（1.1a）", "（1.1b）"]
    assert res.targets["eq:stream"].sub_numbers == {"a": "1.1a", "b": "1.1b"}


def test_figure_group_subfigures():
    src = "# 章 {#sec:c}\n\n![a](x.png)\n![b](y.png)\n: 组 {#fig:g}\n"
    parts, res, _c = _number([(_Part("body", "ch1"), src)])
    g = parts[0][1].blocks[1]
    assert isinstance(g, FigureGroup) and g.label == "图1.1"
    assert res.targets["fig:g"].sub_numbers == {"a": "1.1a", "b": "1.1b"}


def test_appendix_uses_label_not_chapter():
    parts, res, c = _number(
        [(_Part("body", "ch1"), CH1), (_Part("appendix", "app-a", label="A"), APP)]
    )
    assert not c.has_error, [d.format_text() for d in c.items]
    h = next(b for b in parts[1][1].blocks if isinstance(b, Heading) and b.level == 1)
    assert h.label == "附录A  " and h.number is None
    sub = next(b for b in parts[1][1].blocks if isinstance(b, Heading) and b.level == 2)
    assert sub.number == "A.1" and sub.label == "A.1 "
    t = next(b for b in parts[1][1].blocks if isinstance(b, Table))
    assert t.label == "附表A.1"
    e = next(b for b in parts[1][1].blocks if isinstance(b, Equation))
    assert e.label == "（A.1）"
    assert res.chapter_count == 1, "附录不占章号"


def test_unnumbered_part_headings_have_no_numbers():
    parts, res, _c = _number(
        [(_Part("abstract", "abs"), "# 摘　要 {#sec:abs}\n\n正文\n"), (_Part("body", "ch1"), CH1)]
    )
    h = parts[0][1].blocks[0]
    assert isinstance(h, Heading) and h.number is None and h.label is None
    assert res.chapter_count == 1


def test_xref_unresolved_and_unknown_kind_reported():
    _parts, _res, c = _number([(_Part("body", "ch1"), CH1), (_Part("body", "ch2"), CH2)])
    ids = sorted(d.rule_id for d in c.items)
    assert ids == ["XREF/UNKNOWN-KIND", "XREF/UNRESOLVED"]
    unresolved = [d for d in c.items if d.rule_id == "XREF/UNRESOLVED"]
    assert any("fig:nothere" in d.message for d in unresolved)


def test_xref_to_sub_equation_resolves():
    clean2 = CH2.replace("[@fig:nothere]、[@foo:bar]", "")
    _parts, res, c = _number([(_Part("body", "ch1"), CH1), (_Part("body", "ch2"), clean2)])
    assert not c.has_error, [d.format_text() for d in c.items]
    refs = {x.raw: t for x, t, *_ in res.refs}
    assert refs["[@eq:stream@b]"] is not None and refs["[@eq:stream@b]"].sub_numbers["b"] == "2.1b"
    assert refs["[@sec:object]"] is not None and refs["[@sec:object]"].number == "1.1"
    assert refs["[@fig:arch]"] is not None and refs["[@fig:arch]"].label == "图1.1"


def test_duplicate_id_across_parts_is_error():
    src = "# A {#sec:same}\n"
    _parts, _res, c = _number(
        [(_Part("body", "c1"), src), (_Part("body", "c2"), "# B {#sec:same}\n")]
    )
    assert "STRUCT/DUP-ID" in [d.rule_id for d in c.items]


def test_xref_text_patterns():
    refs = "见[@fig:arch]、[@tab:data]、[@eq:line]、[@sec:object]。\n"
    _parts, res, c = _number([(_Part("body", "ch1"), CH1 + refs)])
    assert not c.has_error, [d.format_text() for d in c.items]
    cfg = _profile().data["xref"]
    assert xref_text(res.targets["fig:arch"], None, cfg) == "图1.1"
    assert xref_text(res.targets["tab:data"], None, cfg) == "表1.1"
    assert xref_text(res.targets["eq:line"], None, cfg) == "式（1.1）"
    assert xref_text(res.targets["sec:object"], None, cfg) == "1.1节"
    sub_src = "# 章\n\n$$\nu = 1, \\\nv = 2\n$$ {#eq:stream sub}\n"
    _, res2, _ = _number([(_Part("body", "ch1"), sub_src)])
    assert xref_text(res2.targets["eq:stream"], "b", cfg) == "式（1.1b）"


def test_en_profile_numbering():
    p = _profile("en-technical-report")
    parts, _res, _c = _number([(_Part("body", "ch1"), CH1)], profile=p)
    f = parts[0][1].blocks[1]
    assert isinstance(f, Figure) and f.label.startswith("Fig")
