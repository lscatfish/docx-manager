"""三方比较（docxmgr.review.threeway）：A = 基线审阅稿的段落表，B = 来稿，C = 当前 Markdown。

任务书 brief.md:104：B 和 C 改不同稳定段落 → 无冲突候选；同一段且文本不一致 → 冲突，列出 A/B/C；
没有可靠基线或锚点 → 待处理，不静默猜段。
"""

from __future__ import annotations

import json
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


# ---------------------------------------------------------------------------
# review apply：默认 dry-run，显式批准才落盘
# ---------------------------------------------------------------------------


def _cmp(root: Path, draft: Path, tmp_path: Path) -> dict:
    import contextlib
    import hashlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        assert _run(["-C", str(root), "review", "import", str(draft)]) == 0
        iid = f"in-{hashlib.sha256(draft.read_bytes()).hexdigest()[:12]}"
        assert (
            _run(["-C", str(root), "review", "compare", iid, "--out", str(tmp_path / "cmp.json")])
            == 0
        )
    return json.loads((tmp_path / "cmp.json").read_text(encoding="utf-8"))


def _md(root: Path) -> str:
    return (root / "body" / "01_overview.md").read_text(encoding="utf-8")


def test_apply_without_approval_changes_nothing(tmp_path: Path):
    """默认 dry-run：不带 --approve 的 apply 不改任何文件。"""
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
        comment_text="",
    )
    _cmp(root, draft, tmp_path)
    before = _md(root)
    assert _run(["-C", str(root), "review", "apply", _iid(draft)]) == 0
    assert _md(root) == before, "没批准就落盘了"


def test_apply_only_approved_items_and_keeps_a_backup(tmp_path: Path, capsys):
    """显式批准后才改，只改批准条目；应用前备份、应用后 lint+build 并留 diff。"""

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
        comment_text="",
    )
    cmp_ = _cmp(root, draft, tmp_path)
    (cand,) = [x for x in cmp_["items"] if x["verdict"] == "candidate"]
    n = cmp_["items"].index(cand) + 1  # 编号从 1 起
    before = _md(root)
    capsys.readouterr()
    code = _run(["-C", str(root), "review", "apply", _iid(draft), "--approve", str(n)])
    out = capsys.readouterr().out
    assert code == 0, out
    after = _md(root)
    assert "本装置采用新算法完成计算，结果稳定。" in after and "旧算法" not in after
    assert after.count("\n") == before.count("\n"), "只改这一行的文字，不动行数"
    # 备份与记录
    runs = list((root / "review" / "applied").iterdir())
    assert len(runs) == 1, runs
    backup = next((runs[0] / "backup").rglob("01_overview.md"))
    assert backup.read_text(encoding="utf-8") == before, "应用前的原文备份"
    rec = json.loads((runs[0] / "applied.json").read_text(encoding="utf-8"))
    assert rec["approved"] == [n] and rec["applied"] == [n]
    assert "-本装置采用旧算法" in rec["diff"] and "+本装置采用新算法" in rec["diff"]
    assert rec["lint"]["errors"] == 0 and rec["build"]["exit"] == 0
    assert "新算法" in out


def test_apply_refuses_non_candidates(tmp_path: Path, capsys):
    """冲突 / 待处理 / 批注不能被 --approve：拒绝并说明，一个字都不改。"""
    root = _project(tmp_path / "p")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:overview}\n\n## 背景 {#sec:bg}\n\n"
        + f"{P1}\n\n试验在高温下进行，共重复五次。\n\n{P3}\n",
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
        comment_text="依据？",
    )
    cmp_ = _cmp(root, draft, tmp_path)
    conflict_n = next(i + 1 for i, x in enumerate(cmp_["items"]) if x["verdict"] == "conflict")
    comment_n = next(i + 1 for i, x in enumerate(cmp_["items"]) if x["verdict"] == "comment")
    before = _md(root)
    capsys.readouterr()
    code = _run(
        [
            "-C",
            str(root),
            "review",
            "apply",
            _iid(draft),
            "--approve",
            str(conflict_n),
            "--approve",
            str(comment_n),
        ]
    )
    cap = capsys.readouterr()
    out = cap.out + cap.err  # 拒绝信息在 stderr
    assert code == 1, out
    assert "冲突" in out and "批注" in out and "一个文件都没改" in out
    assert _md(root) == before
    assert not (root / "review" / "applied").exists()


def _iid(draft: Path) -> str:
    import hashlib

    return f"in-{hashlib.sha256(draft.read_bytes()).hexdigest()[:12]}"


def test_apply_rolls_back_when_build_fails(tmp_path: Path):
    """应用后 lint / build 有 error → 源文件从备份还原，项目回到应用前（H9 的精神：不把项目留在坏状态）。
    制造失败：批准"插入"候选，插入的文本是一条水平线（MD/UNSUPPORTED-HR，lint error）。"""
    root = _project(tmp_path / "p")
    # 找一个 lint 会报 error 的写法：未定义的交叉引用 [@eq:nope@]（XREF/UNKNOWN-ID 是 error）
    draft = _draft(
        root,
        tmp_path,
        "b.docx",
        original_text="",
        suffix="",
        delete_text="",
        replace_with="",
        insert_text="---",  # 一条水平线：MD/UNSUPPORTED-HR 是 lint error
        comment_text="",
    )
    cmp_ = _cmp(root, draft, tmp_path)
    cand = next(
        i + 1
        for i, x in enumerate(cmp_["items"])
        if x["verdict"] == "candidate" and x.get("kind") == "insert"
    )
    before = _md(root)
    code = _run(["-C", str(root), "review", "apply", _iid(draft), "--approve", str(cand)])
    assert code == 1
    assert _md(root) == before, "失败后没回滚"
    runs = list((root / "review" / "applied").iterdir())
    rec = json.loads((runs[0] / "applied.json").read_text(encoding="utf-8"))
    assert rec["rolled_back"] is True and rec["applied"] == [] and rec["lint"]["errors"] >= 1
