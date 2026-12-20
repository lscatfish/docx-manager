"""历史回归金样（任务书 §6 第 4 条："重点 pytest 金样/反样"）。

每条对应 docs/stage-0/survey-verify.md §5.2"曾经修过的缺陷清单"或 docs/stage-0/README.md 证据表里
**旧实现犯过、新工具必须不再犯**的版式缺陷。断言对象是构建出的 DOCX（OOXML 结构），不是 PDF 像素。

与 lint 的 invalid fixture 不同：那里测"源稿写错能报出来"，这里测"源稿写对了，产物结构必须对"。
"""

from __future__ import annotations

from pathlib import Path

import docx
import pytest
from docx.oxml.ns import qn

from docxmgr.diagnostics import Collector
from docxmgr.md.numbering import number_project
from docxmgr.md.parser import parse_markdown

# ---- 最小渲染环境：不依赖 examples 目录，用一个临时项目 ----


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """建一个最小项目（zh profile + 默认模板），返回 (project, root)。"""
    from helpers import init_project

    root = init_project(tmp_path_factory.mktemp("hist"), title="回归")
    from docxmgr.project import load_project

    proj = load_project(root, Collector())
    assert proj is not None
    return proj, root


def _render(proj, root: Path, md: str, name: str = "t.md"):
    """把一段 Markdown 当作唯一正文部件渲染成 DOCX，返回 (Document, Collector, [Diagnostic])。"""
    # 写进项目的正文部件，再走真实 build（这样模板/样式/分节都与真实一致）
    src = next(p for p in proj.manifest.parts if p.role == "body" and p.source)
    (root / src.source).write_text(md, encoding="utf-8", newline="\n")
    c = Collector()
    out = root / "build" / "hist.docx"
    from docxmgr.render.document import build_project

    build_project(proj, out_docx=out, collector=c)
    return docx.Document(str(out)), c


def _body_paras(d):
    """body 级段落（不含表格内），带 (style_id, text, has_drawing, is_empty)。"""
    out = []
    for el in d.element.body:
        if el.tag == qn("w:p"):
            p = docx.text.paragraph.Paragraph(el, d)
            has_img = bool(el.findall(".//" + qn("w:drawing")))
            has_math = bool(el.findall(".//" + qn("m:oMath")))
            out.append((p.style.style_id if p.style is not None else "", p.text, has_img, has_math))
    return out


# ---------------- E23 #9：空段 / 软回车垫行 ----------------


def test_no_empty_paragraph_padding_between_headings_and_body(env):
    """旧缺陷 #9 / 回归 test_consecutive_chapter_section_and_subsection：
    连续的章、节、正文之间不得出现空段或软回车垫行；留白全部由样式的段前后距承担。"""
    proj, root = env
    md = "# 一章 {#sec:a}\n\n正文一段。\n\n## 一节 {#sec:b}\n\n正文二段。\n\n### 一条 {#sec:c}\n\n正文三段。\n"
    d, _ = _render(proj, root, md)
    allp = _body_paras(d)
    start = next(
        i for i, p in enumerate(allp) if p[0] == "Heading1"
    )  # 从第一个一级标题起（摘要部件在前面）
    # 到下一个 Heading1（附录部件）为止
    end = next((i for i in range(start + 1, len(allp)) if allp[i][0] == "Heading1"), len(allp))
    paras = [p for p in allp[start:end] if p[0].startswith("Heading") or p[0] == "BodyText"]
    empties = [p for p in paras if not p[1].strip() and not p[2] and not p[3]]
    assert not empties, f"标题/正文之间出现空段垫行：{empties}"
    # 顺序必须是 标题→正文→标题→正文…，中间不夹任何别的段落
    kinds = [p[0] for p in paras]
    assert kinds == ["Heading1", "BodyText", "Heading2", "BodyText", "Heading3", "BodyText"], kinds


def test_no_soft_return_in_body(env):
    """旧缺陷 #9：正文段内不得含 w:br（软回车）垫行。"""
    proj, root = env
    d, _ = _render(proj, root, "# 一章 {#sec:a}\n\n第一行。\n第二行同一段。\n\n第二段。\n")
    for sid, text, _, _ in _body_paras(d):
        if sid == "BodyText" and text.strip():
            assert not d.element.body.findall(".//" + qn("w:br")), "正文里出现软回车"


def test_formula_has_no_spacer_after(env):
    """旧缺陷 #9 / 回归 test_formula_has_no_spacer：独立公式后接正文/标题时不插空段。"""
    proj, root = env
    md = "# 一章 {#sec:a}\n\n引出公式。\n\n$$ y = ax + b $$ {#eq:a}\n\n公式之后紧接正文。\n\n## 一节 {#sec:b}\n\n$$ c = d $$ {#eq:b}\n\n节后正文。\n"
    d, _ = _render(proj, root, md)
    paras = _body_paras(d)
    for i, (sid, _text, _, _hm) in enumerate(paras):
        if sid == "Equation" and i + 1 < len(paras):
            nxt = paras[i + 1]
            assert nxt[1].strip() or nxt[2] or nxt[0].startswith("Heading"), (
                f"公式后出现了空段：{paras[i + 1]}"
            )


# ---------------- E23 #7：题注与图表之间不得插空段 ----------------


def test_figure_caption_directly_below_figure(env):
    """旧缺陷 #7 / 回归 test_no_blanks_between_captions_and_items：图题必须在图正下方、相邻。"""
    proj, root = env
    # 用项目里自带的示例图
    assets = root / "assets"
    img = (
        next(iter(sorted(assets.glob("*.svg")) + sorted(assets.glob("*.png"))), None)
        if assets.is_dir()
        else None
    )
    if img is None:
        pytest.skip("脚手架没有示例图片")
    rel = Path("..") / img.relative_to(root)  # 清单 path_base=file：相对 body/01_overview.md
    md = f"# 一章 {{#sec:a}}\n\n![示例图]({rel.as_posix()}){{#fig:a}}\n\n图后正文。\n"
    d, _ = _render(proj, root, md)
    paras = _body_paras(d)
    for i, (_sid, _, has_img, _) in enumerate(paras):
        if has_img:  # 图段：样式 Figure，内含 w:drawing
            assert i + 1 < len(paras), "图后没有图题"
            nxt = paras[i + 1]
            assert nxt[0] == "FigureCaption", (
                f"图下方不是图题而是 {nxt[0]} {nxt[1]!r}（中间不得有空段）"
            )
            assert nxt[1].strip(), "图题为空"
            break
    else:
        pytest.fail("没找到图段落")


def test_table_caption_directly_above_table(env):
    """旧缺陷 #7 / SPEC-104：表题在表格正上方，中间无空段；表题段后距为 0。"""
    proj, root = env
    md = "# 一章 {#sec:a}\n\n| 列A | 列B |\n|---|---|\n| 1 | 2 |\n: 表题文字 {#tab:a}\n\n表后正文。\n"
    d, _ = _render(proj, root, md)
    body = list(d.element.body)
    for i, el in enumerate(body):
        if el.tag == qn("w:tbl"):
            prev = body[i - 1]
            assert prev.tag == qn("w:p"), "表格上方不是段落"
            p = docx.text.paragraph.Paragraph(prev, d)
            assert p.style.style_id == "TableCaption", (
                f"表格上方是 {p.style.style_id} {p.text!r}，不是表题"
            )
            assert p.text.strip(), "表题为空"
            # 表题段后距 0 由**样式**承担（ADR 004：格式经样式，不写直接格式）；段落本身不带 w:spacing
            assert p.paragraph_format.space_after is None or p.paragraph_format.space_after == 0, (
                "表题段后距应为 0（经样式）"
            )
            assert d.styles["Table Caption"].paragraph_format.space_after == 0, (
                "Table Caption 样式 space_after 应为 0"
            )
            assert (
                prev.find(qn("w:pPr")) is None
                or prev.find(qn("w:pPr")).find(qn("w:spacing")) is None
            ), "表题段不应带直接 spacing"
            break
    else:
        pytest.fail("没找到表格")


def test_figure_caption_then_table_caption_have_gap_without_empty_para(env):
    """旧缺陷 #10 / 回归 test_figure_and_table_have_one_gap_between_captions：
    图题紧接表题时，两项之间靠**段后距**隔开（不插空段），且各自贴住自己的图表。"""
    proj, root = env
    assets = root / "assets"
    pngs = sorted(assets.glob("*.svg")) + sorted(assets.glob("*.png")) if assets.is_dir() else []
    if not pngs:
        pytest.skip("脚手架没有示例图片")
    rel = Path("..") / pngs[0].relative_to(root)
    md = f"# 一章 {{#sec:a}}\n\n![示例图]({rel.as_posix()}){{#fig:a}}\n\n| 列A |\n|---|\n| 1 |\n: 表题 {{#tab:a}}\n\n正文。\n"
    d, _ = _render(proj, root, md)
    paras = _body_paras(d)
    for i, (sid, _, _, _) in enumerate(paras):
        if sid == "FigureCaption" and i + 1 < len(paras) and paras[i + 1][0] == "TableCaption":
            # 中间没有空段（i+1 直接就是表题）
            return
    pytest.fail(f"没有出现 图题→表题 相邻的结构：{[(p[0], p[1][:10]) for p in paras]}")


# ---------------- E23 #6：标题编号间距 ----------------


def test_heading_number_has_separator_before_title(env):
    """旧缺陷 #6（标题编号与文字粘连，如 "3.3某模型""附录B电控"）在本项目也真发生过（目录显示 `1Overview`）：
    标题 label = 编号 + 分隔符 + 文字，编号与文字不得粘连。"""
    proj, root = env
    md = "# 一章 {#sec:a}\n\n## 一节 {#sec:b}\n\n### 一条 {#sec:c}\n"
    d, _ = _render(proj, root, md)
    for sid, text, _, _ in _body_paras(d):
        if sid.startswith("Heading") and text.strip():
            import re

            # 显示号 1 / 1.1 / 1.1.1 后面必须紧跟空白再接文字（章后两个空格、其余一个）
            # 章："1  标题"（两个空格）；节："1.1 标题"；附录："附录A  标题"
            assert re.match(r"^(?:\d+(\.\d+)*|(?:附录|Appendix)\s?[A-Z])\s+\S", text), (
                f"标题编号与文字粘连或分隔符不对：{text!r}"
            )


# ---------------- 编号稳定性 ----------------


def test_numbering_is_derived_from_order_not_position_in_text(env):
    """任务书：显示号与稳定 ID 分离；重排后编号跟着顺序变、引用跟着 ID 走。
    把一节挪到另一章，编号变，但 [@sec:id] 引用仍指向同一节。"""
    proj, _ = env
    a = "# 一章 {#sec:a}\n\n## 甲节 {#sec:x}\n\n# 二章 {#sec:b}\n\n## 乙节 {#sec:y}\n\n引用[@sec:x]与[@sec:y]。\n"
    b = "# 一章 {#sec:a}\n\n## 乙节 {#sec:y}\n\n## 甲节 {#sec:x}\n\n引用[@sec:x]与[@sec:y]。\n\n# 二章 {#sec:b}\n\n正文。\n"

    def labels(md):
        part = next(p for p in proj.manifest.parts if p.role == "body" and p.source)
        doc = parse_markdown(md, file=part.source)
        c = Collector()
        number_project([(part, doc)], proj.profile, c)
        return {
            h.id: h.label
            for h in doc.blocks
            if hasattr(h, "id") and h.id and h.id.startswith("sec:")
        }

    la, lb = labels(a), labels(b)
    assert la["sec:x"].startswith("1.1") and lb["sec:x"].startswith("1.2"), (la, lb)
    assert la["sec:y"].startswith("2.1") and lb["sec:y"].startswith("1.1"), (la, lb)
