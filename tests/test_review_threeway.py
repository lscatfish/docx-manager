"""三方比较（docxmgr.review.threeway）：A = 基线审阅稿的段落表，B = 来稿，C = 当前 Markdown。

任务书 brief.md:104：B 和 C 改不同稳定段落 → 无冲突候选；同一段且文本不一致 → 冲突，列出 A/B/C；
没有可靠基线或锚点 → 待处理，不静默猜段。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import incoming_fixture

from helpers import _run, init_project

P1 = "本装置采用旧算法完成计算，结果稳定。"
P2 = "试验在常温下进行，共重复三次。"
P3 = "详见附录的原始记录。"


def _project(tmp_path: Path) -> Path:
    """一个三段正文的项目；build + export 得到基线 A。"""
    root = init_project(tmp_path, title="三方")
    (root / "body" / "01_overview.md").write_text(
        f"# 概述 {{#sec:overview}}\n\n## 背景 {{#sec:bg}}\n\n{P1}\n\n{P2}\n\n{P3}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "build"]) == 0
    assert _run(["-C", str(root), "review", "export"]) == 0
    return root


def _draft(root: Path, tmp_path: Path, name: str, **kw) -> Path:
    return incoming_fixture.inject(
        next((root / "build").glob("*.docx")),
        tmp_path / name,
        after_bookmark="_Ref_sec_bg",
        **kw,
    )


def _compare(root: Path, draft: Path, tmp_path: Path) -> dict:
    import json

    assert _run(["-C", str(root), "review", "import", str(draft)]) == 0
    rec = json.loads(
        next((root / "review" / "inbox").glob("in-*/incoming.json")).read_text(encoding="utf-8")
    )
    import contextlib
    import io

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = _run(
            [
                "-C",
                str(root),
                "review",
                "compare",
                rec["incoming_id"],
                "--out",
                str(tmp_path / "cmp.json"),
            ]
        )
    assert code == 0, buf.getvalue()
    return json.loads((tmp_path / "cmp.json").read_text(encoding="utf-8"))


def test_b_changed_paragraph_c_untouched_is_candidate(tmp_path: Path):
    """不同段可合并：B 改了第 1 段，C 没动 → 候选（B 的改动可直接采纳）。"""
    root = _project(tmp_path / "p")
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="本装置采用",
        suffix="完成计算，结果稳定。",
        delete_text="旧算法",
        replace_with="新算法",
        insert_text="",
    )
    cmp_ = _compare(root, draft, tmp_path)
    cands = [c for c in cmp_["items"] if c["verdict"] == "candidate"]
    assert len(cands) == 1, cmp_["items"]
    c = cands[0]
    assert c["anchor_id"] == "sec:bg" and c["A"] == P1 and c["C"] == P1
    assert c["B"] == "本装置采用新算法完成计算，结果稳定。"
    assert c["patch"] == {"file": "body/01_overview.md", "line": 5, "from": P1, "to": c["B"]}
    assert (root / "body" / "01_overview.md").read_text(encoding="utf-8").splitlines()[
        4
    ] == P1  # 行号是真的
    assert cmp_["summary"] == {
        "candidate": 1,
        "comment": 1,  # 夹具默认带 1 条批注
        "conflict": 0,
        "pending": 0,
        "format_only": 0,
        "needs_human": 0,
    }


def test_same_paragraph_changed_in_both_b_and_c_is_conflict(tmp_path: Path):
    """同一段且文本不一致 → 冲突，列出 A/B/C，保留谁改了什么。"""
    root = _project(tmp_path / "p")
    # C 改了第 2 段；B 也改了第 2 段
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:overview}\n\n## 背景 {#sec:bg}\n\n"
        f"{P1}\n\n试验在高温下进行，共重复五次。\n\n{P3}\n",
        encoding="utf-8",
        newline="\n",
    )
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="试验在",
        suffix="下进行，共重复三次。",
        delete_text="常温",
        replace_with="低温",
        insert_text="",
    )
    cmp_ = _compare(root, draft, tmp_path)
    (cf,) = [c for c in cmp_["items"] if c["verdict"] == "conflict"]
    assert cf["A"] == P2
    assert cf["B"] == "试验在低温下进行，共重复三次。"
    assert cf["C"] == "试验在高温下进行，共重复五次。"
    assert "两边都改了" in cf["advice"]


def test_format_only_and_comment_are_listed_but_not_applied(tmp_path: Path):
    """纯格式修订不动、批注不是替换命令：都列出来（verdict 各自），不产生 patch。"""
    root = _project(tmp_path / "p")
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="",
        suffix="",
        delete_text="",
        replace_with="",
        insert_text="",
        format_text=P3,  # 第 3 段只是被加粗了，文字没变
    )
    cmp_ = _compare(root, draft, tmp_path)
    kinds = {c["verdict"] for c in cmp_["items"]}
    assert kinds == {"format_only", "comment"}, kinds
    fmt = next(c for c in cmp_["items"] if c["verdict"] == "format_only")
    assert fmt["context"] == P3 and "patch" not in fmt and "不采纳" in fmt["advice"]
    cm = next(c for c in cmp_["items"] if c["verdict"] == "comment")
    assert cm["comment"] == "这句需要补依据。" and cm["anchor_id"] == "sec:bg" and "patch" not in cm


def test_unresolved_draft_is_pending_not_guessed(tmp_path: Path):
    """没有可靠锚点 → 待处理，不静默猜段。"""
    root = _project(tmp_path / "p")
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="本装置采用",
        suffix="完成计算，结果稳定。",
        delete_text="旧算法",
        replace_with="新算法",
        insert_text="",
    )
    import zipfile

    with zipfile.ZipFile(draft) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["word/document.xml"] = parts["word/document.xml"].replace(
        b'w:name="_Ref_', b'w:name="_Toc'
    )
    with zipfile.ZipFile(draft, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    cmp_ = _compare(root, draft, tmp_path)
    assert cmp_["status"] == "unresolved" and cmp_["items"] == []
    assert "待处理" in cmp_["note"]


def test_insert_paragraph_is_candidate_located_after_previous(tmp_path: Path):
    """B 新增一段：C 没动它前面那段 → 候选插入，位置 = 前一段之后（patch 带 after）。"""
    root = _project(tmp_path / "p")
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="本装置采用",
        suffix="完成计算，结果稳定。",
        delete_text="",
        replace_with="",
        insert_text="试验环境见附录。",
    )
    cmp_ = _compare(root, draft, tmp_path)
    (c,) = [x for x in cmp_["items"] if x.get("kind") == "insert"]
    assert c["verdict"] == "candidate" and c["B"] == "试验环境见附录。"
    # 夹具里插入段紧跟在节标题之后：候选"插在该节开头"，patch.after_heading 指向该节
    assert c["patch"]["after_heading"] == "sec:bg" and c["patch"]["insert"] == "试验环境见附录。"
    assert c["patch"]["line"] == 5  # C 里该节第一段的行号（插在它前面）


def test_insert_after_a_paragraph_c_changed_is_conflict(tmp_path: Path):
    """B 在某段之后新增一段，而那段 C 改了 → 冲突（插在哪要人定）。"""
    root = _project(tmp_path / "p")
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="本装置采用",
        suffix="完成计算，结果稳定。",
        delete_text="旧算法",
        replace_with="新算法",
        insert_text="试验环境见附录。",
    )  # 替换段在第 1 段位置，插入段紧跟它
    # C 把第 1 段改得和 B 不一样（且不是 B 的版本）
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:overview}\n\n## 背景 {#sec:bg}\n\n本装置采用改进算法完成计算，结果稳定。\n\n"
        + f"{P2}\n\n{P3}\n",
        encoding="utf-8",
        newline="\n",
    )
    cmp_ = _compare(root, draft, tmp_path)
    (c,) = [x for x in cmp_["items"] if x.get("kind") == "insert"]
    # C 里第 1 段 = "本装置采用改进算法…"：既不是 A（旧算法）也不是 B（新算法）→ 替换段冲突，
    # 插入段跟着冲突（它前面的那段两边都动了）
    assert c["verdict"] == "conflict" and "前面的那段在 C 里已经变了" in c["advice"], c


def test_delete_paragraph_when_c_untouched_is_candidate_delete(tmp_path: Path):
    """B 整段删除、C 没动 → 候选删除（patch.to 为空）。"""
    root = _project(tmp_path / "p")
    # 来稿里把第 2 段整段放进 <w:del>
    import zipfile

    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="",
        suffix="",
        delete_text="",
        replace_with="",
        insert_text="",
        comment_text="",
    )
    with zipfile.ZipFile(next((root / "build").glob("*.docx"))) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    doc = parts["word/document.xml"].decode("utf-8")
    old = f"<w:r><w:t>{P2}</w:t></w:r>"
    assert old in doc, "build 出的 docx 里第 2 段的 run 形态和预想不同"
    doc = doc.replace(
        old,
        f'<w:del w:id="910" w:author="审阅人" w:date="2026-12-20T10:00:00Z"><w:r><w:delText>{P2}</w:delText></w:r></w:del>',
        1,
    )
    parts["word/document.xml"] = doc.encode("utf-8")
    with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    cmp_ = _compare(root, draft, tmp_path)
    (d,) = [x for x in cmp_["items"] if x.get("kind") == "delete"]
    assert d["verdict"] == "candidate" and d["A"] == P2 and d["C"] == P2 and d["patch"]["to"] == ""
