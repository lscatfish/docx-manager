"""阶段 5：审阅稿导出与来稿回收。本文件先放 review export（基线登记）。"""

from __future__ import annotations

import hashlib
import json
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


@pytest.mark.parametrize("sub", ["import", "list"])
def test_unimplemented_review_subcommands_say_so(tmp_path: Path, capsys, sub):
    """s5-archive / s5-threeway 还没做：子命令存在但明说未实现，不假装成功。"""
    root = init_project(tmp_path, title="审阅4")
    capsys.readouterr()
    code = _run(["-C", str(root), "review", sub])
    out = capsys.readouterr()
    assert code == 2, (sub, out.out, out.err)
    assert "未实现" in (out.err + out.out), (sub, out.err, out.out)
