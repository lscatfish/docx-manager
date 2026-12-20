"""来稿读取器：从一份带修订 / 批注的 docx 里读出**结构化**的改动，每条定位到锚点。

原则（任务书 brief.md:103）：读出批注和修订，**分开登记**；同处"删旧、插新"识别为替换；纯样式修订
可见但不采纳；批注不是替换正文的命令；移动 / 表格 / 公式 / 嵌入对象等不能可靠解析的标"待人工"。

只读 ``word/document.xml`` 与 ``word/comments.xml`` 的标准元素，不碰媒体、不假设目录结构
（WPS 往返会改写它们，见 docs/stage-5/survey-revisions.md）。
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


def _q(tag: str) -> str:
    return f"{{{W}}}{tag}"


@dataclass
class Op:
    """一处修订。kind：insert / delete / format / para_merge / unparseable。"""

    kind: str
    text: str = ""
    rid: str | None = None  # w:id
    detail: str = ""  # 格式修订的说明 / 待人工的原因


@dataclass
class ParagraphChange:
    """一个段落上的改动汇总。"""

    index: int  # 在 document.xml 里是第几个 <w:p>（0 起，含表格里的）
    anchor: str | None  # 该段落所属的最近书签名（_Ref_…），没有就 None
    kind: str  # replace / insert / delete / format / comment_only / unparseable
    ops: list[Op] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)  # 锚在这个段落里的批注 ID
    context: str = ""  # 段落的现行文本（含插入、不含删除），给核对表用
    deleted: str = ""  # 段落里被删的文字合起来
    inserted: str = ""  # 段落里插入的文字合起来
    prev_context: str = ""  # 来稿里它前一段的现行文本：新增段落的定位靠它
    prev_is_heading: bool = False  # 前一段是节标题（含节书签）：新增段就插在该节开头
    in_table: bool = False  # 在表格单元格里：核对表里要显眼；结构类修订才标待人工


@dataclass
class Comment:
    cid: str
    author: str  # 已换代号
    date: str | None
    text: str
    anchors: list[str] = field(default_factory=list)  # 锚到的书签名（可能空）


@dataclass
class Draft:
    path: Path
    paragraphs: list[ParagraphChange] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)
    authors: dict[str, str] = field(default_factory=dict)  # 真名 → 代号（真名只在内存里）
    warnings: list[str] = field(default_factory=list)

    @property
    def changed(self) -> list[ParagraphChange]:
        return [p for p in self.paragraphs if p.kind != "clean"]


def read_draft(
    path: Path,
    *,
    aliases: dict[str, str] | None = None,
    section_bookmarks: set[str] | None = None,
) -> Draft:
    """读一份来稿。``aliases`` 可给作者代号的既定映射（同一批来稿代号一致）。

    ``section_bookmarks``：节级锚点的书签名集合（来自基线登记的 anchors，标题类 ID 的那些）。
    节书签之后的段落都归它，直到下一个节书签；图 / 表 / 公式的书签只管自己所在的段落——
    它们出现在正文中间，若也"延续"下去，后面的正文段会被错归给最近的那张图。
    """
    with zipfile.ZipFile(path) as z:
        doc = etree.fromstring(z.read("word/document.xml"))
        cm_xml = z.read("word/comments.xml") if "word/comments.xml" in z.namelist() else None
    draft = Draft(path=path, authors=dict(aliases or {}))
    _read_comments(cm_xml, draft)
    _read_paragraphs(doc, draft, section_bookmarks or set())
    _attach_comment_anchors(doc, draft)
    return draft


def _alias(draft: Draft, author: str | None) -> str:
    if not author:
        return "未知作者"
    if author not in draft.authors:
        draft.authors[author] = f"作者{len(draft.authors) + 1}"
    return draft.authors[author]


def _text_of(el, *, deleted: bool) -> str:
    """元素下所有 w:t（现行）或 w:delText（被删）的文字。"""
    tag = _q("delText") if deleted else _q("t")
    return "".join(t.text or "" for t in el.iter(tag))


def _read_comments(cm_xml, draft: Draft) -> None:
    if cm_xml is None:
        return
    root = etree.fromstring(cm_xml)
    for c in root.findall("w:comment", NS):
        cid = c.get(_q("id"))
        if cid is None:
            continue
        # w:initials 可能含真名：不读。
        draft.comments.append(
            Comment(
                cid=cid,
                author=_alias(draft, c.get(_q("author"))),
                date=c.get(_q("date")),
                text="\n".join(
                    "".join(t.text or "" for t in p.iter(_q("t"))) for p in c.findall("w:p", NS)
                ).strip(),
            )
        )


# 样本外 / 不能可靠解析的修订元素：遇到就标待人工，不猜
UNPARSEABLE = {
    "moveFrom": "移动修订（moveFrom）",
    "moveTo": "移动修订（moveTo）",
    "moveFromRangeStart": "移动范围",
    "moveToRangeStart": "移动范围",
    "cellIns": "表格单元格插入",
    "cellDel": "表格单元格删除",
    "cellMerge": "表格单元格合并",
    "tblPrChange": "表格属性修订",
    "trPrChange": "表格行属性修订",
    "tcPrChange": "表格单元格属性修订",
    "sectPrChange": "节属性修订",
    "tblGridChange": "表格网格修订",
    "numberingChange": "编号修订",
}
FORMAT_TAGS = {"rPrChange": "字符格式", "pPrChange": "段落格式"}


def _read_paragraphs(doc, draft: Draft, section_bookmarks: set[str]) -> None:
    body = doc.find("w:body", NS)
    if body is None:
        return
    prev_context = ""
    prev_is_heading = False
    current_section: str | None = None
    last_bookmark: str | None = None  # 调用方没给节书签集合时：最近的书签就是锚点
    # 批注范围：按文档顺序把 commentRangeStart/End 映射到所在段落
    open_comments: list[str] = []
    in_table = False
    for idx, p in enumerate(body.iter(_q("p"))):
        in_table = any(a.tag == _q("tc") for a in p.iterancestors())
        # 书签：节级书签（标题）之后的段落都归它，直到下一个节书签；图 / 表 / 公式的书签
        # 只管自己所在的段落——它们出现在正文中间，若也"延续"，后面的正文段会被错归给最近的图。
        own: list[str] = []
        for b in p.findall(".//w:bookmarkStart", NS):
            name = b.get(_q("name")) or ""
            if name.startswith("_Ref_"):
                own.append(name)
                if name in section_bookmarks:
                    current_section = name
        if own:
            last_bookmark = own[-1]
        own_sections = [n for n in own if n in section_bookmarks]
        own_others = [n for n in own if n not in section_bookmarks]
        anchor = (own_sections or own_others or [current_section or last_bookmark])[0]
        ops: list[Op] = []
        deleted_parts: list[str] = []
        inserted_parts: list[str] = []
        unparseable = False
        has_fmt = False
        for el in p.iter():
            tag = etree.QName(el).localname
            if tag == "ins":
                t = _text_of(el, deleted=False)
                ops.append(Op("insert", t, el.get(_q("id"))))
                inserted_parts.append(t)
            elif tag == "del":
                t = _text_of(el, deleted=True)
                if not t and len(el) == 0:
                    # 自闭合 <w:del/> 在 pPr/rPr 里：段落标记被删 = 与下一段合并
                    if any(etree.QName(a).localname == "rPr" for a in el.iterancestors()):
                        ops.append(
                            Op("para_merge", "", el.get(_q("id")), "段落标记被删：与下一段合并")
                        )
                    else:
                        ops.append(Op("delete", "", el.get(_q("id"))))
                else:
                    ops.append(Op("delete", t, el.get(_q("id"))))
                    deleted_parts.append(t)
            elif tag in FORMAT_TAGS:
                has_fmt = True
                ops.append(Op("format", "", el.get(_q("id")), FORMAT_TAGS[tag]))
            elif tag in UNPARSEABLE:
                unparseable = True
                ev = _text_of(el, deleted=tag == "moveFrom")
                if tag == "moveFrom":
                    deleted_parts.append(ev)  # 证据保留：移走的文字算"删了什么"
                elif tag == "moveTo":
                    inserted_parts.append(ev)
                ops.append(
                    Op(
                        "unparseable",
                        ev,
                        el.get(_q("id")),
                        UNPARSEABLE[tag],
                    )
                )
            elif tag == "commentRangeStart":
                cid = el.get(_q("id"))
                if cid is not None:
                    open_comments.append(cid)
        # 表格结构类修订挂在 tcPr / trPr / tblPr 上（不在 <w:p> 里）：看该段所在的单元格 / 行 / 表。
        # 同一个结构修订会被它覆盖的每个段落各看到一次，所以每个 holder 只让它的**第一段**登记。
        if in_table:
            tc = next((a for a in p.iterancestors() if a.tag == _q("tc")), None)
            tr = next((a for a in p.iterancestors() if a.tag == _q("tr")), None)
            tbl = next((a for a in p.iterancestors() if a.tag == _q("tbl")), None)
            for holder, pr_tag in ((tc, "tcPr"), (tr, "trPr"), (tbl, "tblPr")):
                if holder is None or holder.find(".//w:p", NS) is not p:
                    continue  # 不是该 holder 的第一段
                pr = holder.find(f"w:{pr_tag}", NS)
                if pr is None:
                    continue
                for el in pr.iter():
                    tag = etree.QName(el).localname
                    if tag in UNPARSEABLE:
                        unparseable = True
                        ops.append(Op("unparseable", "", el.get(_q("id")), UNPARSEABLE[tag]))

        cmts_here = list(open_comments)
        for el in p.findall(".//w:commentRangeEnd", NS):
            cid = el.get(_q("id"))
            if cid in open_comments:
                open_comments.remove(cid)
        has_ins = any(o.kind == "insert" for o in ops)
        has_del = any(o.kind == "delete" for o in ops)
        has_merge = any(o.kind == "para_merge" for o in ops)
        if unparseable:
            kind = "unparseable"
        elif has_ins and has_del:
            kind = "replace"
        elif has_ins:
            kind = "insert"
        elif has_del:
            kind = "delete"
        elif has_merge:
            kind = "para_merge"
        elif has_fmt:
            kind = "format"
        elif cmts_here:
            kind = "comment_only"
        else:
            kind = "clean"
        # 现行文本 = 不在任何 del/moveFrom 下的 w:t
        ctx_parts = []
        for t in p.iter(_q("t")):
            if any(etree.QName(a).localname in ("del", "moveFrom") for a in t.iterancestors()):
                continue
            ctx_parts.append(t.text or "")
        pc = ParagraphChange(
            prev_context=prev_context,
            prev_is_heading=prev_is_heading,
            index=idx,
            anchor=anchor,
            kind=kind,
            ops=ops,
            comments=cmts_here,
            context="".join(ctx_parts),
            deleted="".join(deleted_parts),
            inserted="".join(inserted_parts),
        )
        # 表格单元格里的文字修订是常见小改动，照常登记（任务书点名的是"表格结构"）：
        # cellIns / cellDel / cellMerge / tblPrChange 等结构类修订才标待人工（见 UNPARSEABLE）。
        pc.in_table = in_table
        draft.paragraphs.append(pc)
        if pc.context.strip():
            prev_context = pc.context
        prev_is_heading = bool(own_sections)
        if has_fmt and kind == "format":
            draft.warnings.append(f"段落 {idx}：纯格式修订（可见，默认不采纳）")
    if open_comments:
        draft.warnings.append(f"{len(open_comments)} 条批注的范围没有闭合")


def _attach_comment_anchors(doc, draft: Draft) -> None:
    by_id = {c.cid: c for c in draft.comments}
    for p in draft.paragraphs:
        for cid in p.comments:
            if cid in by_id and p.anchor and p.anchor not in by_id[cid].anchors:
                by_id[cid].anchors.append(p.anchor)
    known = {p for p in draft.paragraphs for p in p.comments}
    for c in draft.comments:
        if c.cid not in known:
            draft.warnings.append(f"批注 {c.cid} 没有锚到任何段落（孤儿批注）")
