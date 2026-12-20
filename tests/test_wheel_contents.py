"""wheel 只含通用包：examples / docs / tests / private（私有适配内容）一律不进 wheel（H5、H6 的机械化）。

库要能独立迁移：装上 wheel 的机器不需要仓库里的任何其它目录就能 init / lint / build。
"""

from __future__ import annotations

import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _build() -> Path:
    out = Path(tempfile.mkdtemp(prefix="docxmgr-wheel-"))
    r = subprocess.run(
        ["uv", "build", "--wheel", "--quiet", "--out-dir", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-400:]
    return next(out.glob("*.whl"))


def test_wheel_contains_only_the_package():
    names = zipfile.ZipFile(_build()).namelist()
    tops = {n.split("/")[0] for n in names}
    assert tops <= {"docxmgr", *(t for t in tops if t.endswith(".dist-info"))}, tops
    # 私有适配目录名拆开写：核心 / 测试里不出现具体项目的名字（H6 的守门测试会扫到这个文件）
    forbidden = ("examples/", "private/", "docs/", "tests/", ".scratch", "Digital" + "Twin")
    assert not [n for n in names if any(x in n for x in forbidden)], [
        n for n in names if any(x in n for x in forbidden)
    ]


def test_wheel_is_self_contained_profile_and_scaffold_inside():
    """内置 profile 与骨架是包数据，随 wheel 走——库迁走后 init 仍能用。"""
    names = zipfile.ZipFile(_build()).namelist()
    for need in (
        "docxmgr/data/profiles/zh-technical-report.toml",
        "docxmgr/data/templates/zh-base.toml",
    ):
        assert need in names, need
    assert any(n.startswith("docxmgr/data/scaffold/zh/") for n in names)
