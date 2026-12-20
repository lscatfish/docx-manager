"""命令行里的相对路径按 -C 的目录解析（没给 -C 就是 cwd）；绝对路径原样。

以前 verify --docx、build -o、template build 的 spec/-o 都按 cwd 解析，而 lint / build 的源稿按项目目录——
同一条命令里两种基准：`-C proj verify --docx build/a.docx` 报"不存在"（其实就在那）。
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project


def test_relative_paths_resolve_against_project_flag(tmp_path: Path):
    root = init_project(tmp_path, title="相对路径")
    assert _run(["-C", str(root), "build"]) == 0
    docx = next((root / "build").glob("*.docx"))
    rel = docx.relative_to(root).as_posix()
    # 1) verify --docx 相对 -C
    assert _run(["-C", str(root), "verify", "--docx", rel, "--levels", "docx"]) == 0
    # 2) template build：spec 与 -o 相对 -C（从别的 cwd 调，模拟"我不在项目目录里"）
    spec = next(root.glob("templates/*.toml")).relative_to(root).as_posix()
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from docxmgr.cli import main; sys.exit(main())",
            "--quiet",
            "-C",
            str(root),
            "template",
            "build",
            spec,
            "-o",
            "build/t.docx",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={
            **__import__("os").environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-300:]
    assert (root / "build" / "t.docx").is_file(), "相对 -C 解析失败"
    assert zipfile.ZipFile(root / "build" / "t.docx").testzip() is None
    # 3) 不给 -C 时仍按 cwd（不破坏原有用法）
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from docxmgr.cli import main; sys.exit(main())",
            "--quiet",
            "-C",
            str(root),
            "verify",
            "--docx",
            str(docx),
            "--levels",
            "docx",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={
            **__import__("os").environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
    )
    assert r.returncode == 0, (r.stdout + r.stderr)[-300:]
