"""assets.path_base 多一个取值 "assets"：图片路径相对 assets.root（清单登记的资源目录）。

以前只有 file（相对 .md）/ root（相对项目根）；assets.root 这个键在路径解析里没人读。
真实项目最自然的约定——图集中放一个目录、Markdown 里写相对它的路径——做不到，
只能把图堆到项目根或每章 ../图片/。真实项目试点暴露。
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project


def _project(tmp_path: Path, path_base: str) -> Path:
    """把样例的图搬到 img/sub/ 下，正文里改写成相对图片目录的路径 sub/pic.svg。"""
    root = init_project(tmp_path, title="资源根")
    (root / "img" / "sub").mkdir(parents=True)
    src = next((root / "assets").glob("*.svg"))
    (root / "img" / "sub" / "pic.svg").write_bytes(src.read_bytes())
    md = root / "body" / "01_overview.md"
    # 把第一张图**连同它的属性块**一起换掉——只换 ![…]() 会留下原来的 {#fig:arch width=100mm}，
    # 拼成两个属性块 → MD/INLINE-IMAGE，图根本没成为 Figure，两条测试都在测一个坏夹具。
    md.write_text(
        re.sub(
            r"!\[[^\]]*\]\([^)]*\)(\{[^}]*\})*",
            "![样图](sub/pic.svg){#fig:arch}",  # ID 不改：正文别处的 [@fig:arch] 还要能解析
            md.read_text(encoding="utf-8"),
            count=1,
        ),
        encoding="utf-8",
        newline="\n",
    )
    t = (root / "document.toml").read_text(encoding="utf-8")
    t = re.sub(
        r'\[assets\]\nmanifest = "assets.toml"\nroot = "[^"]*"\npath_base = "[^"]*"',
        f'[assets]\nmanifest = "assets.toml"\nroot = "img"\npath_base = "{path_base}"',
        t,
    )
    assert f'path_base = "{path_base}"' in t and 'root = "img"' in t, t[
        t.index("[assets]") : t.index("[assets]") + 120
    ]
    (root / "document.toml").write_text(t, encoding="utf-8", newline="\n")
    return root


def _lint(root: Path, capsys) -> list[dict]:
    capsys.readouterr()
    # 配置错误退出 3 也要能读到诊断（第三条测的就是它）；只排除 2（命令行参数错误）
    assert _run(["--format", "json", "-C", str(root), "lint"]) != 2
    return json.loads(capsys.readouterr().out)["diagnostics"]


def test_path_base_assets_resolves_against_assets_root(tmp_path: Path, capsys):
    """path_base = "assets"：Markdown 里写 sub/pic.svg → <assets.root>/sub/pic.svg。lint 不报缺图，DOCX 里有图。"""
    root = _project(tmp_path / "a", "assets")
    diags = _lint(root, capsys)
    assert not [x for x in diags if x["rule_id"] == "ASSET/MISSING"], diags
    assert _run(["-C", str(root), "build"]) == 0
    z = zipfile.ZipFile(next((root / "build").glob("*.docx")))
    assert any(n.startswith("word/media/") for n in z.namelist()), "DOCX 里没有图"


def test_path_base_root_still_means_project_root(tmp_path: Path, capsys):
    """path_base = "root" 语义不变：相对项目根。同样的写法在根下找不到（图在 img/ 下）→ ASSET/MISSING。
    两个测试用同一份文件、同一个写法，只差 path_base——这条断言失败得了。"""
    root = _project(tmp_path / "r", "root")
    diags = _lint(root, capsys)
    assert [x for x in diags if x["rule_id"] == "ASSET/MISSING"], "root 不该偷偷变成 assets.root"


def test_path_base_rejects_unknown_value(tmp_path: Path, capsys):
    """写错取值是配置错误（CFG/SCHEMA），不能静默当成 file。"""
    root = _project(tmp_path / "x", "assets")
    t = (
        (root / "document.toml")
        .read_text(encoding="utf-8")
        .replace('path_base = "assets"', 'path_base = "elsewhere"')
    )
    (root / "document.toml").write_text(t, encoding="utf-8", newline="\n")
    diags = _lint(root, capsys)
    assert any(x["rule_id"] == "CFG/SCHEMA" and "path_base" in x["message"] for x in diags), diags
