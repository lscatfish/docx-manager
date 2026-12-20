"""来稿读取器（docxmgr.review.reader）：按 docs/stage-5/survey-revisions.md 的真实形态，用合成夹具测。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import revisions_fixture as fx

from docxmgr.review.reader import read_draft

SEC = {"_Ref_sec_overview"}


def _read(tmp_path: Path):
    return read_draft(fx.write_fixture(tmp_path / "来稿.docx"), section_bookmarks=SEC)


def test_revision_and_comments_are_registered_separately(tmp_path: Path):
    """任务书：读出批注和修订，分开登记。批注不是替换正文的命令——它不进 ops，只进 comments。"""
    d = _read(tmp_path)
    assert len(d.comments) == 1 and d.comments[0].text == "句子之间缺乏衔接"
    kinds = [p.kind for p in d.changed]
    assert kinds.count("comment_only") == 1
    co = next(p for p in d.changed if p.kind == "comment_only")
    assert co.comments == ["58"] and co.ops == [], "批注段落不该有替换正文的操作"


def test_delete_plus_insert_in_same_paragraph_is_replacement(tmp_path: Path):
    """同处"删旧、插新"识别为替换，不能只执行删除。del 与 ins 之间隔着别的 run / 书签也算。"""
    d = _read(tmp_path)
    (rep,) = [p for p in d.changed if p.kind == "replace"]
    assert rep.deleted == "采用旧算法" and rep.inserted == "采用新算法"
    assert [o.kind for o in rep.ops] == ["delete", "insert"]
    assert "采用新算法" in rep.context and "采用旧算法" not in rep.context  # 现行文本含插入不含删除


def test_pure_insert_delete_and_paragraph_merge(tmp_path: Path):
    d = _read(tmp_path)
    ins = [p for p in d.changed if p.kind == "insert"]
    dele = [p for p in d.changed if p.kind == "delete"]
    (merge,) = [p for p in d.changed if p.kind == "para_merge"]
    assert ins and all(p.inserted and not p.deleted for p in ins)
    assert dele and all(p.deleted and not p.inserted for p in dele)
    assert merge.ops[0].detail.startswith("段落标记被删"), (
        "自闭合 <w:del/> 是段落合并，不是文字删除"
    )


def test_format_only_revision_is_visible_but_not_a_patch(tmp_path: Path):
    """纯样式修订默认不采纳但要可见：kind=format，有 warning，没有 insert/delete 操作。"""
    d = _read(tmp_path)
    (fmt,) = [p for p in d.changed if p.kind == "format"]
    assert [o.kind for o in fmt.ops] == ["format"] and fmt.ops[0].detail == "字符格式"
    assert fmt.context == "只是加粗了"  # 文字没变
    assert any("纯格式修订" in w and f"段落 {fmt.index}" in w for w in d.warnings)


def test_moves_and_table_revisions_are_flagged_for_a_human(tmp_path: Path):
    """复杂移动、表格结构…不能可靠解析 → 标待人工且保留证据（原文留着）。"""
    d = _read(tmp_path)
    un = [p for p in d.changed if p.kind == "unparseable"]
    assert len(un) == 2
    (mv,) = [p for p in un if any("移动修订" in o.detail for o in p.ops)]
    assert mv.deleted == "被移走的" and mv.inserted == "被移来的"  # 证据保留
    # 表格单元格里的文字修订不标待人工（那是常见小改动），但要有 in_table 标记让核对表显眼；
    # 标待人工的是表格结构类修订（cellIns / cellMerge / tblPrChange…），夹具里放一个 cellMerge
    tbl = next(p for p in d.paragraphs if p.in_table and p.kind == "insert")
    assert tbl.kind == "insert" and tbl.inserted == "格内插入" and tbl.in_table
    # 表格结构类修订（cellMerge）→ 待人工
    (struct,) = [p for p in un if any("表格单元格合并" in o.detail for o in p.ops)]
    assert struct.in_table and struct.context == "合并后的单元"
    assert len(un) == 2  # 移动 + 表格结构；单元格里的文字修订不算


def test_anchors_follow_sections_not_figures(tmp_path: Path):
    """节书签延续到下一节；图 / 表 / 公式的书签只管自己那段——否则后面的正文全归给最近的图。"""
    d = _read(tmp_path)
    by = {p.index: p for p in d.paragraphs}
    assert by[1].anchor == "_Ref_fig_arch"  # 图书签所在的段
    assert by[2].anchor == "_Ref_sec_overview" and by[7].anchor == "_Ref_sec_overview"
    assert d.comments[0].anchors == ["_Ref_sec_overview"]
    # 不给节书签集合时：退化成"最近的书签"（调用方没基线的情形），仍能给出一个锚点
    d2 = read_draft(fx.write_fixture(tmp_path / "b.docx"))
    assert d2.paragraphs[2].anchor == "_Ref_fig_arch"


def test_author_is_aliased_and_initials_never_leak(tmp_path: Path):
    """作者信息分布在四处（survey §7.3 第 8 条）：输出只带代号，w:initials 可能含真名，绝不读。"""
    d = _read(tmp_path)
    assert d.comments[0].author == "作者1"
    import json

    blob = json.dumps(
        {
            "c": [(c.cid, c.author, c.text) for c in d.comments],
            "p": [(p.kind, p.context) for p in d.paragraphs],
        },
        ensure_ascii=False,
    )
    assert "甲乙丙" not in blob and "甲" not in blob.replace("甲乙丙", ""), "真名 / initials 泄漏"
    # 同一批来稿代号一致：传入既定映射
    d3 = read_draft(fx.write_fixture(tmp_path / "c.docx"), aliases={"乙": "作者1", "甲": "作者2"})
    assert d3.comments[0].author == "作者2"


def test_clean_document_has_no_changes(tmp_path: Path):
    """没有修订也没有批注的 docx：changed 为空，不报 warning。"""
    import zipfile

    p = tmp_path / "clean.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(
            "word/document.xml",
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>干净</w:t></w:r></w:p></w:body></w:document>",
        )
    d = read_draft(p)
    assert d.changed == [] and d.comments == [] and d.warnings == []
