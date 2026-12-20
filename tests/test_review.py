"""阶段 5：审阅稿导出与来稿回收。本文件先放 review export（基线登记）。"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _export(root: Path) -> tuple[int, dict, Path]:
    """导出一次，返回 (退出码, 最新那份基线, 它的路径)。旧基线保留（不删旧版），所以取最新的。"""
    code = _run(["-C", str(root), "review", "export"])
    files = sorted((root / "review").glob("bl-*/baseline.json"), key=lambda p: p.stat().st_mtime_ns)
    assert files, "没有生成基线"
    assert len({p.parent.name for p in files}) == len(files), "同一个基线 ID 出现了两份"
    path = files[-1]
    return code, json.loads(path.read_text(encoding="utf-8")), path


def test_export_writes_a_content_addressed_baseline(tmp_path: Path, capsys):
    """任务书：导出审阅稿时绑定 baseline ID、源 commit 或完整归档、锚点、模板及版本。
    baseline ID 内容寻址：同一份源稿 + 模板 + 产物 → 同一个 ID，不依赖时间或路径。"""
    root = init_project(tmp_path, title="审阅")
    assert _run(["-C", str(root), "build"]) == 0
    capsys.readouterr()
    code, bl, path = _export(root)
    assert code == 0
    assert path.parent.name == bl["baseline_id"]
    assert bl["baseline_id"].startswith("bl-") and len(bl["baseline_id"]) == 15
    # 源：每个 Markdown / TOML 的 sha256 都在，且与磁盘一致
    src = {e["path"]: e["sha256"] for e in bl["source"]["files"]}
    assert src["body/01_overview.md"] == _sha(root / "body" / "01_overview.md")
    assert src["assets.toml"] == _sha(root / "assets.toml")
    assert bl["source"]["commit"] is None  # tmp_path 不是 git 仓库：如实为 null，不编
    # 模板及版本
    assert bl["template"]["path"] == "templates/base.docx"
    assert bl["template"]["sha256"] == _sha(root / "templates" / "base.docx")
    # 产物
    assert bl["docx"]["sha256"] == _sha(next((root / "build").glob("*.docx")))
    # 锚点：稳定 ID → {书签名, 源文件, 显示号}；标题 / 图 / 公式都要在
    assert bl["anchors"]["sec:overview"]["bookmark"] == "_Ref_sec_overview"
    assert bl["anchors"]["sec:overview"]["source"] == "body/01_overview.md"
    assert bl["anchors"]["fig:arch"]["bookmark"] == "_Ref_fig_arch"
    # 骨架 01_overview.md:26 有 $$ {#eq:pass-rate}：公式的锚点也要在（第一版漏了它——
    # 用 getattr(b,"id") + 猜子节点名的递归，没按顶层块遍历）
    assert bl["anchors"]["eq:pass-rate"]["bookmark"] == "_Ref_eq_pass_rate"
    # 再导出一次：ID 不变（内容没变）
    assert _export(root)[1]["baseline_id"] == bl["baseline_id"]


def test_baseline_id_changes_when_source_changes(tmp_path: Path):
    """源稿改了一个字 → ID 必须变；否则来稿回收会把它对到错误的基线上。"""
    root = init_project(tmp_path, title="审阅2")
    _run(["-C", str(root), "build"])
    _, bl1, _ = _export(root)
    f = root / "body" / "01_overview.md"
    f.write_text(f.read_text(encoding="utf-8") + "\n改了一行。\n", encoding="utf-8")
    _run(["-C", str(root), "build"])
    _, bl2, _ = _export(root)
    assert bl2["baseline_id"] != bl1["baseline_id"]


def test_export_without_build_refuses(tmp_path: Path, capsys):
    """审阅稿必须对应真实产物：没 build 过就不生成基线（退出 3），不能凭源稿空造一份。"""
    root = init_project(tmp_path, title="审阅3")
    assert _run(["-C", str(root), "review", "export"]) == 3
    out = capsys.readouterr()
    assert "build" in (out.out + out.err)
    assert not (root / "review").exists()


@pytest.mark.parametrize("sub", ["list"])  # apply 已实现（见 test_review_threeway.py）
def test_unimplemented_review_subcommands_say_so(tmp_path: Path, capsys, sub):
    """s5-archive / s5-threeway 还没做：子命令存在但明说未实现，不假装成功。"""
    root = init_project(tmp_path, title="审阅4")
    capsys.readouterr()
    code = _run(["-C", str(root), "review", sub])
    out = capsys.readouterr()
    assert code == 2, (sub, out.out, out.err)
    assert "未实现" in (out.err + out.out), (sub, out.err, out.out)


def _incoming(root: Path, tmp: Path, name: str = "来稿.docx", **kw) -> Path:
    sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
    import incoming_fixture

    return incoming_fixture.make_incoming(
        root, tmp / name, **kw
    )  # tmp 是 pytest 的 tmp_path：不依赖 .scratch/


def test_import_archives_the_original_and_links_to_baseline(tmp_path: Path, capsys):
    """任务书：来稿原件单独归档，可查到对应的发出版本；没有可靠基线或锚点就输出待处理，不静默猜段。
    归档按内容寻址（同一份来稿导两次不产生两份）、不覆写。"""

    root = init_project(tmp_path, title="归档")
    assert _run(["-C", str(root), "build"]) == 0
    assert _run(["-C", str(root), "review", "export"]) == 0
    incoming = _incoming(root, tmp_path / "inc1", original_text="这一段", suffix="的后半句。")
    capsys.readouterr()
    assert _run(["-C", str(root), "review", "import", str(incoming)]) == 0
    out = capsys.readouterr().out
    boxes = list((root / "review" / "inbox").iterdir())
    assert len(boxes) == 1 and boxes[0].name.startswith("in-"), boxes
    rec = json.loads((boxes[0] / "incoming.json").read_text(encoding="utf-8"))
    assert rec["sha256"] == _sha(incoming) and rec["original_name"] == "来稿.docx"
    assert (boxes[0] / "original.docx").read_bytes() == incoming.read_bytes(), "原件逐字节归档"
    # 关联到基线：来稿里的 _Ref_ 书签对上了基线的锚点
    assert (
        rec["baseline_id"]
        == json.loads(
            next((root / "review").glob("bl-*/baseline.json")).read_text(encoding="utf-8")
        )["baseline_id"]
    )
    assert rec["status"] == "anchored"
    assert rec["summary"] == {"replace": 1, "insert": 1, "comment_only": 1}
    assert rec["comments"] == [
        {
            "id": "950",
            "author": "作者1",
            "text": "这句需要补依据。",
            "anchors": ["sec:overview"],  # 关联到基线后给稳定 ID，不是书签名
        }
    ]
    assert "审阅人真名" not in json.dumps(rec, ensure_ascii=False), "initials 不得进归档记录"
    # 再导一次同一份：不产生第二份归档（内容寻址）
    assert _run(["-C", str(root), "review", "import", str(incoming)]) == 0
    assert len(list((root / "review" / "inbox").iterdir())) == 1
    # 不同内容的另一份来稿：各归各的，互不覆盖（固定目录名做不到这一点）
    other = _incoming(root, tmp_path / "inc2", name="另一份.docx", replace_with="别处改的")
    assert _run(["-C", str(root), "review", "import", str(other)]) == 0
    boxes = {
        b.name: b for b in (root / "review" / "inbox").iterdir()
    }  # 目录名是 in-<sha>，顺序不定
    assert len(boxes) == 2
    assert (
        boxes[f"in-{_sha(incoming)[:12]}"] / "original.docx"
    ).read_bytes() == incoming.read_bytes()
    assert (boxes[f"in-{_sha(other)[:12]}"] / "original.docx").read_bytes() == other.read_bytes()
    # 核对表：人可读，列出每条改动的锚点 / 类型 / 删了什么 / 加了什么 / 批注意见
    assert "替换后的新句" in out and "应被替换的旧句" in out and "这句需要补依据。" in out
    assert "_Ref_sec_overview" in out or "sec:overview" in out


def test_import_without_anchors_is_pending_not_guessed(tmp_path: Path, capsys):
    """来稿对不上任何基线锚点（比如旧构建器的 _Toc 书签）：status = unresolved，输出待处理，不猜。"""

    root = init_project(tmp_path, title="归档2")
    _run(["-C", str(root), "build"])
    _run(["-C", str(root), "review", "export"])
    incoming = _incoming(root, tmp_path / "inc", name="旧稿.docx")
    # 把来稿里所有 _Ref_ 书签改名成 _Toc…，模拟旧构建器
    import zipfile

    with zipfile.ZipFile(incoming) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["word/document.xml"] = re.sub(
        rb'w:name="_Ref_', b'w:name="_Toc', parts["word/document.xml"]
    ).replace(b'w:name="_Ref', b'w:name="_Toc')
    with zipfile.ZipFile(incoming, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    capsys.readouterr()
    assert _run(["-C", str(root), "review", "import", str(incoming)]) == 0
    out = capsys.readouterr().out
    rec = json.loads(
        next((root / "review" / "inbox").glob("in-*/incoming.json")).read_text(encoding="utf-8")
    )
    assert rec["status"] == "unresolved" and rec["baseline_id"] is None
    assert "待处理" in out and "锚点" in out
