"""可迁移性实证：在一个与仓库无关的全新环境里只装 wheel，init → lint → build → verify。

这是 brief.md:119 的过关标准（在没有任何具体项目的目录也能安装并初始化合成项目）的机械化版本。
用 uv 在临时目录建独立 venv、装刚 build 的 wheel；cwd 不在仓库里，环境变量清掉 PYTHONPATH。
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _wheel() -> Path:
    out = Path(tempfile.mkdtemp(prefix="docxmgr-mig-wheel-"))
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


def _clean_env() -> dict:
    env = {
        k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")
    }
    env["PYTHONIOENCODING"] = "utf-8"
    return env


@pytest.mark.office
def test_fresh_env_wheel_only_init_lint_build():
    """子进程里跑真实 CLI：conftest 的公式桩管不到这里，骨架正文带公式，所以需要真的 Office（见 conftest）。"""
    whl = _wheel()
    base = Path(tempfile.mkdtemp(prefix="docxmgr-mig-"))
    venv = base / "venv"
    # 只装 wheel，不装项目本身；依赖（lxml、python-docx、Pillow…）由 uv 从 wheel 的元数据解析
    r = subprocess.run(
        ["uv", "venv", "-q", str(venv)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
    )
    assert r.returncode == 0, r.stderr[-300:]
    r = subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "-q",
            "--python",
            str(venv / "Scripts" / "python.exe"),
            f"{whl}[svg]",
        ],  # extra：只装 wheel 也能装可选依赖
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
    )
    assert r.returncode == 0, r.stderr[-500:]
    exe = venv / "Scripts" / "docxmgr.exe"
    assert exe.is_file(), "console_script 没装上"
    proj = base / "demo"
    r = subprocess.run(
        [str(exe), "--quiet", "init", "--title", "迁移实证", str(proj)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
        cwd=base,
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-500:]
    r = subprocess.run(
        [str(exe), "-C", str(proj), "lint"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
        cwd=base,
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-600:]
    r = subprocess.run(
        [str(exe), "-C", str(proj), "build"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
        cwd=base,
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-600:]
    docx = next((proj / "build").glob("*.docx"))
    assert zipfile.ZipFile(docx).testzip() is None
    # 这个环境里没有仓库：包数据（profile / 骨架 / 模板规格）全在 wheel 里
    assert not (base / "src").exists() and not (base / "examples").exists()


def test_wheel_does_not_assume_repo_layout():
    """提示文本不能写死仓库里的样例路径（templates/base.toml 是样例的文件名，不是所有项目的）。"""
    names = zipfile.ZipFile(_wheel()).namelist()
    hits = []
    for n in names:
        if n.endswith(".py"):
            src = zipfile.ZipFile(_wheel()).read(n).decode("utf-8", "replace")
            if "templates/base.toml" in src or "examples/" in src:
                hits.append(n)
    assert not hits, hits
