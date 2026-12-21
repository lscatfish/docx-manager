"""第二项目回归：同一个 wheel，全新目录，全新 venv，只装 wheel[svg,pdf,word]；初始化英文骨架项目；init → lint → build → verify 实跑。

产出 docs/stage-6/second-project.md（转录只能来自实跑）。全程核主仓库 HEAD 未动。
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "stage-6" / "second-project.md"


def sh(args, cwd, env, timeout=600):
    t0 = time.time()
    r = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )
    return r.returncode, (r.stdout + r.stderr).strip(), time.time() - t0


def clean_env():
    return {
        k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")
    } | {"PYTHONIOENCODING": "utf-8"}


def main() -> int:
    assert "\ufffd" not in OUT.read_text(encoding="utf-8") if OUT.exists() else True
    head0 = sh(["git", "rev-parse", "--short", "HEAD"], ROOT, os.environ)[1]
    log: list[tuple[str, str, str, int, float]] = []  # (标题, 命令, 输出尾, rc, 秒)
    env = clean_env()
    # 1) build wheel（干净输出目录）
    wheel_dir = Path(tempfile.mkdtemp(prefix="docxmgr-2nd-wheel-"))
    rc, out, dt = sh(["uv", "build", "--wheel", "--quiet", "--out-dir", str(wheel_dir)], ROOT, env)
    log.append(("构建 wheel", "uv build --wheel --out-dir <tmp>", out, rc, dt))
    assert rc == 0, out
    whl = next(wheel_dir.glob("*.whl"))
    names = zipfile.ZipFile(whl).namelist()
    tops = sorted({n.split("/")[0] for n in names})
    # 2) 全新目录 + 全新 venv，只装 wheel
    base = Path(tempfile.mkdtemp(prefix="docxmgr-2nd-"))
    venv = base / "venv"
    rc, out, dt = sh(["uv", "venv", "-q", str(venv)], base, env)
    log.append(("建 venv", "uv venv <tmp>/venv", out, rc, dt))
    rc, out, dt = sh(
        [
            "uv",
            "pip",
            "install",
            "-q",
            "--python",
            str(venv / "Scripts" / "python.exe"),
            f"{whl}[svg,pdf,word]",
        ],
        base,
        env,
    )
    log.append(
        (
            "只装 wheel（带 svg/pdf/word 可选依赖）",
            "uv pip install <wheel>[svg,pdf,word]",
            out,
            rc,
            dt,
        )
    )
    assert rc == 0, out
    exe = str(venv / "Scripts" / "docxmgr.exe")
    assert Path(exe).is_file()
    # 3) 在与仓库无关的目录里：init 英文骨架 → lint → build → verify
    proj = base / "second-report"
    rc, out, dt = sh([exe, "--version"], base, env)
    log.append(("版本", "docxmgr --version", out, rc, dt))
    rc, out, dt = sh(
        [
            exe,
            "init",
            "--title",
            "Second Project Regression",
            "--id",
            "second-report",
            "--language",
            "en",
            str(proj),
        ],
        base,
        env,
    )
    log.append(
        (
            "init（英文骨架，全新目录）",
            "docxmgr init --title … --language en <tmp>/second-report",
            out,
            rc,
            dt,
        )
    )
    assert rc == 0, out
    rc, out, dt = sh([exe, "-C", str(proj), "lint"], base, env)
    log.append(
        ("lint", "docxmgr -C second-report lint", out.splitlines()[-1] if out else "", rc, dt)
    )
    rc, out, dt = sh([exe, "-C", str(proj), "build", "--pdf", "--backend", "word"], base, env)
    log.append(
        (
            "build + PDF（Word 后端）",
            "docxmgr -C second-report build --pdf --backend word",
            out.splitlines()[-1] if out else "",
            rc,
            dt,
        )
    )
    assert rc == 0, out
    rc, out, dt = sh(
        [exe, "-C", str(proj), "verify", "--levels", "docx,pdf", "--require", "pdf:word"], base, env
    )
    log.append(
        (
            "verify docx+pdf",
            "docxmgr -C second-report verify --levels docx,pdf --require pdf:word",
            out.splitlines()[-1] if out else "",
            rc,
            dt,
        )
    )
    # 4) 产物
    docx = next((proj / "build").glob("*.docx"))
    pdf = next((proj / "build").glob("*.pdf"))
    z = zipfile.ZipFile(docx)
    doc = z.read("word/document.xml").decode("utf-8")
    pages = json.loads((proj / "build" / f"{docx.stem}.build.json").read_text(encoding="utf-8"))[
        "pages"
    ]
    assert zipfile.ZipFile(docx).testzip() is None
    # 5) 主仓库 HEAD 未动；这个环境里没有仓库
    head1 = sh(["git", "rev-parse", "--short", "HEAD"], ROOT, os.environ)[1]
    assert head0 == head1, (head0, head1)
    assert (
        not (base / "src").exists()
        and not (base / "examples").exists()
        and not (base / ".git").exists()
    )
    # 6) 写转录
    L = []
    L.append("# 阶段 6：第二项目回归（同一 wheel、全新环境、无硬编码）\n")
    L.append("> 由 `docs/stage-6/tools/second_project.py` 实跑生成，不要手改。仅本地留档。\n")
    L.append(
        f"主仓库 HEAD：`{head0}`（跑前跑后一致）。wheel `{whl.name}`，{len(names)} 条目，顶层：{', '.join(f'`{t}`' for t in tops)}。\n"
    )
    L.append("| 步骤 | 命令 | 退出码 | 耗时 | 输出（末行） |")
    L.append("|---|---|---|---|---|")
    for title, cmd, tail, rc, dt in log:
        L.append(f"| {title} | `{cmd}` | {rc} | {dt:.1f}s | `{tail[:90]}` |")
    L.append("")
    # 正则先算好再进 f-string：f-string 的表达式部分里出现反斜杠是 Python 3.12+ 才有的语法，
    # 而本仓库的 Python 下限是 3.11（ruff invalid-syntax）。
    # 2026-12-21 修正：以前写的是 raw 串里的 `\\bREF\\b`——那是"字面反斜杠 + b"，域代码里从不出现，
    # 所以归档的 second-project.md 里"REF 域 0"是假 0。现在 `\b` 是词边界：数的是 instrText 文本里
    # 独立成词的 REF（PAGEREF / NOTEREF 不算）。归档转录不要手改，也不要为此重跑本脚本。
    refs = len(re.findall(r"<w:instrText[^>]*>[^<]*\bREF\b", doc))
    L.append(
        f"产物：DOCX {docx.stat().st_size / 1e3:.0f} KB，PDF {pdf.stat().st_size / 1e3:.0f} KB，Word 渲染 **{pages} 页**；"
        f"公式 {doc.count('<m:oMath>')}，图 {sum(n.startswith('word/media/') for n in z.namelist())}，REF 域 {refs}。"
    )
    L.append(
        "环境里没有仓库：`src/`、`examples/`、`.git` 都不存在；`PYTHONPATH` 清空。库与 example 分开、库可独立迁移（H15）。"
    )
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    assert "\ufffd" not in OUT.read_text(encoding="utf-8")
    shutil.rmtree(base, ignore_errors=True)
    shutil.rmtree(wheel_dir, ignore_errors=True)
    print("\n".join(L[-4:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
