"""三方比较：A = 基线审阅稿的段落表，B = 来稿（读取器的输出），C = 当前 Markdown。

任务书 brief.md:104。每个 B 里有改动的段落给出一个裁决：

- ``candidate``  候选：A 在 C 里原样存在（C 没动这段）→ B 的改动可以直接采纳；给出 patch（文件、from、to）
- ``conflict``   冲突：同一段 C 也改了（C 里最像 A 的段落与 A 不同）→ 列出 A / B / C，不替人决定
- ``pending``    待处理：来稿对不上任何锚点 / 基线没有这段 → 不静默猜段
- ``format_only`` 纯格式修订：可见，不采纳，不产生 patch
- ``comment``    批注：意见，不是替换正文的命令；列出锚点与文本
- ``needs_human`` 样本外（移动 / 表格结构）：待人工

**不落盘**（dry-run 是默认且目前唯一的行为；应用是 review apply 的事）。
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import Path

from .reader import ParagraphChange

SIMILAR = 0.6  # C 里"最像 A"的段落至少要这么像才算对应段（否则视为 C 删了这段）


def _norm(s: str) -> str:
    """比较用的归一化：去全部空白、全角转半角、小写。Word 往返会改空格与引号，这些不算改字。"""
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"\s+", "", s).lower()


def _md_paragraphs(project) -> list[tuple[str, str, str, int]]:
    """C：当前 Markdown 的段落 → [(锚点 ID, 源文件, 纯文本, 行号)]。锚点 = 最近的带 ID 的标题。"""
    from ..md.model import Heading, Para
    from ..md.parser import parse_markdown

    out = []
    for part in project.manifest.parts:
        if part.source is None:
            continue
        f: Path = project.root / part.source
        if not f.is_file():
            continue
        section = None
        for b in parse_markdown(f.read_text(encoding="utf-8"), file=part.source).blocks:
            if isinstance(b, Heading) and b.id:
                section = b.id
            elif isinstance(b, Para):
                from ..md.model import plain_text

                text = plain_text(b.children)
                if text.strip():
                    out.append((section, part.source, text, b.src.line_start))
    return out


def _find_in_c(
    a_text: str, c_paras: list[tuple[str, str, str, int]], anchor_id: str | None
) -> tuple[str, str, int | None, float]:
    """在 C 里找 A 对应的段落：先找归一化后完全相等的；找不到就在同一锚点下找最像的。

    返回 (C 文本, 文件, 行号, 相似度)。完全相等时相似度为 1.0。
    """
    na = _norm(a_text)
    pool = [p for p in c_paras if anchor_id is None or p[0] == anchor_id] or c_paras
    for _anchor, f, text, line in pool:
        if _norm(text) == na:
            return text, f, line, 1.0
    best, score = None, 0.0
    for _anchor, f, text, line in pool:
        r = difflib.SequenceMatcher(None, na, _norm(text)).ratio()
        if r > score:
            best, score = (text, f, line), r
    if best and score >= SIMILAR:
        return best[0], best[1], best[2], score
    return "", "", None, score


def a_text_of(p: ParagraphChange) -> str:
    """A 文本（来稿改动前的样子）。

    replace：现行文本里的插入换回删除；insert：现行文本去掉插入；
    delete：现行文本 + 删除文字（位置拿不到，拼在后面——只用于比对，不用于落盘）。
    """
    if p.inserted and p.inserted in p.context:
        return p.context.replace(p.inserted, p.deleted, 1)
    return p.context + p.deleted


def compare(project, baseline: dict, draft, *, baseline_id: str | None, anchored: bool) -> dict:
    """返回 {status, baseline_id, summary, items, note}。items 的顺序按来稿里出现的顺序。"""
    a_paras: list[dict] = baseline.get("paragraphs", []) if baseline else []
    id_of = (
        {v["bookmark"]: k for k, v in (baseline or {}).get("anchors", {}).items()}
        if baseline
        else {}
    )
    c_paras = _md_paragraphs(project)
    items: list[dict] = []
    summary: dict[str, int] = dict.fromkeys(
        ("candidate", "conflict", "pending", "format_only", "comment", "needs_human"), 0
    )

    if not anchored or baseline is None:
        return {
            "schema_version": 1,
            "status": "unresolved",
            "baseline_id": None,
            "summary": summary,
            "items": [],
            "note": "待处理：来稿没有对上任何基线的锚点，不静默猜段。先确认来稿是从哪份审阅稿改的（review list），"
            "或重新导出基线后再试。",
        }

    for p in draft.changed:
        anchor_id = id_of.get(p.anchor) if p.anchor else None
        if p.kind == "comment_only" or (p.kind == "clean" and p.comments):
            for cid in p.comments:
                summary["comment"] += 1
                cm = next((c for c in draft.comments if c.cid == cid), None)
                items.append(
                    {
                        "verdict": "comment",
                        "anchor_id": anchor_id,
                        "comment_id": cid,
                        "comment": cm.text if cm else "",
                        "author": cm.author if cm else "",
                        "context": p.context,
                        "advice": "批注是意见，不是替换正文的命令；由人决定怎么改。",
                    }
                )
            continue
        if anchor_id is None:
            summary["pending"] += 1
            items.append(
                {
                    "verdict": "pending",
                    "anchor_id": None,
                    "kind": p.kind,
                    "context": p.context,
                    "deleted": p.deleted,
                    "inserted": p.inserted,
                    "advice": "待处理：这段来稿里没有可靠锚点（或基线里没有这个锚点），不猜它对应 Markdown 的哪一段。",
                }
            )
            continue
        if p.kind == "format":
            summary["format_only"] += 1
            items.append(
                {
                    "verdict": "format_only",
                    "anchor_id": anchor_id,
                    "kind": p.kind,
                    "context": p.context,
                    "detail": [o.detail for o in p.ops],
                    "advice": "纯格式修订：可见，默认不采纳（格式由模板与 profile 决定，不从审阅稿回收）。",
                }
            )
            continue
        if p.kind == "unparseable" or p.kind == "para_merge":
            summary["needs_human"] += 1
            items.append(
                {
                    "verdict": "needs_human",
                    "anchor_id": anchor_id,
                    "kind": p.kind,
                    "context": p.context,
                    "deleted": p.deleted,
                    "inserted": p.inserted,
                    "detail": [o.detail for o in p.ops if o.detail],
                    "advice": "待人工核对："
                    + "；".join(o.detail for o in p.ops if o.detail)
                    + "。证据已保留，工具不猜。",
                }
            )
            continue
        # replace / insert / delete
        if p.kind == "insert" and not p.deleted:
            # 新增一段（A 为空）。位置：① 前一段是节标题 → 插在该节开头；② 否则靠"前一段"在 C 里定位
            prev_text = getattr(p, "prev_context", "") or ""
            prev_is_heading = bool(getattr(p, "prev_is_heading", False))
            if prev_is_heading:
                # C 里该节的第一段（没有就插在节末）
                first = next((x for x in c_paras if x[0] == anchor_id), None)
                summary["candidate"] += 1
                items.append(
                    {
                        "verdict": "candidate",
                        "anchor_id": anchor_id,
                        "kind": p.kind,
                        "A": "",
                        "B": p.inserted,
                        "C": first[2] if first else "",
                        "in_table": p.in_table,
                        "advice": "B 在这一节开头新增一段；锚点可靠：可作为候选插入（默认不落盘）。",
                        "patch": {
                            "file": first[1] if first else None,
                            "line": first[3] if first else None,
                            "after_heading": anchor_id,
                            "insert": p.inserted,
                        },
                    }
                )
                continue
            if not prev_text.strip():
                summary["pending"] += 1
                items.append(
                    {
                        "verdict": "pending",
                        "anchor_id": anchor_id,
                        "kind": p.kind,
                        "context": p.context,
                        "inserted": p.inserted,
                        "advice": "待处理：新增段落前面没有可定位的段落，工具不猜插在哪。",
                    }
                )
                continue
            c_prev, c_file, c_line, score = _find_in_c(prev_text, c_paras, anchor_id)
            if score < 0.999:
                summary["conflict"] += 1
                items.append(
                    {
                        "verdict": "conflict",
                        "anchor_id": anchor_id,
                        "kind": p.kind,
                        "A": "",
                        "B": p.inserted,
                        "C": "",
                        "similarity": round(score, 3),
                        "advice": "B 新增了一段，但它前面的那段在 C 里已经变了：请人工决定插在哪。",
                    }
                )
                continue
            summary["candidate"] += 1
            items.append(
                {
                    "verdict": "candidate",
                    "anchor_id": anchor_id,
                    "kind": p.kind,
                    "A": "",
                    "B": p.inserted,
                    "C": "",
                    "in_table": p.in_table,
                    "advice": "B 新增一段；C 没动它前面的那段：可作为候选插入（默认不落盘）。",
                    "patch": {
                        "file": c_file,
                        "line": c_line,
                        "after": c_prev,
                        "insert": p.inserted,
                    },
                }
            )
            continue
        a_text = a_text_of(p)
        base_same = next(
            (x for x in a_paras if x["anchor"] == p.anchor and _norm(x["text"]) == _norm(a_text)),
            None,
        )
        if base_same:
            a_text = base_same["text"]
        c_text, c_file, c_line, score = _find_in_c(a_text, c_paras, anchor_id)
        b_text = p.context if p.kind != "delete" else ""
        item = {
            "verdict": None,
            "anchor_id": anchor_id,
            "kind": p.kind,
            "A": a_text,
            "B": b_text,
            "C": c_text,
            "file": c_file,  # C 的位置（找不到对应段时为空）
            "line": c_line,
            "in_table": p.in_table,
            "similarity": round(score, 3),
            "advice": "",
        }
        if score >= 0.999:
            item["verdict"] = "candidate"
            item["advice"] = "C 没动这段：B 的改动可直接采纳（默认只是候选，不落盘）。"
            item["patch"] = {"file": c_file, "line": c_line, "from": c_text, "to": b_text}
            if p.kind == "delete":
                item["advice"] = "B 删了这段，C 没动：可作为候选删除（默认不落盘）。"
            if p.in_table:
                item["advice"] += " 注意：改动在表格单元格里。"
        elif c_line is None:
            item["verdict"] = "conflict"
            item["advice"] = "C 里找不到这段（可能已删除或改得面目全非）：两边都动了，请人工合并。"
        else:
            item["verdict"] = "conflict"
            item["advice"] = (
                f"两边都改了这段（C 与 A 相似度 {score:.2f}）：请人工合并，保留谁改了什么。"
            )
        summary[item["verdict"]] += 1
        items.append(item)

    return {
        "schema_version": 1,
        "status": "compared",
        "baseline_id": baseline_id,
        "summary": summary,
        "items": items,
        "note": "默认 dry-run：这里只给出候选补丁与核对表，不落盘。应用请用 review apply 并逐条批准。",
    }
