"""docxmgr init：从骨架模板初始化项目。"""

from __future__ import annotations

import argparse
import importlib.resources
import re
import sys
from datetime import date
from pathlib import Path

from ..commands import finish, note
from ..diagnostics import Collector
from ..exitcodes import OK, USAGE
from ..template.build import build_docx, load_spec

SKIP = {"__init__.py", "__pycache__"}
# init 拥有的文件：--force 时可覆盖；其余（正文、图片、README）永不覆盖用户内容
OWNED = {"document.toml", "assets.toml", "references.toml", ".gitattributes", ".gitignore"}
OWNED_DIRS = {"templates"}


def _slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    if s:
        return s
    # 非拉丁标题（如纯中文）无法生成有意义 slug：用 report + 日期，并提示用户 --id
    return "report-" + date.today().strftime("%Y%m%d")


def _walk(root):
    """遍历随包目录（Traversable），产出 (相对路径字符串, 文件 Traversable)。"""
    for entry in root.iterdir():
        if entry.name in SKIP:
            continue
        if entry.is_dir():
            for sub in _walk(entry):
                yield f"{entry.name}/{sub[0]}", sub[1]
        else:
            yield entry.name, entry


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "init",
        help="在目录中初始化新项目（骨架 + 基准模板）",
        description="初始化新项目：复制骨架、生成排版基准模板、写入 document.toml。",
    )
    p.add_argument(
        "directory", type=Path, nargs="?", default=Path("."), help="目标目录（默认当前目录）"
    )
    p.add_argument("--title", required=True, help="报告标题")
    p.add_argument("--id", help="项目 ID（默认由标题生成）")
    p.add_argument(
        "--language",
        choices=("zh", "en"),
        default="zh",
        help="骨架与基线 profile 的语言（默认 zh）",
    )
    p.add_argument("--force", action="store_true", help="目标目录已有 document.toml 时覆盖")
    p.set_defaults(handler=run, needs_project=False)


def run(ns: argparse.Namespace) -> int:
    target = ns.directory.resolve()
    if (target / "document.toml").exists() and not ns.force:
        print(f"错误：{target / 'document.toml'} 已存在（加 --force 覆盖）", file=sys.stderr)
        return USAGE
    pid = ns.id or _slugify(ns.title)
    zh = ns.language == "zh"
    prof = "zh-technical-report" if zh else "en-technical-report"
    tpl_name = "zh-base" if zh else "en-base"

    target.mkdir(parents=True, exist_ok=True)
    (target / "templates").mkdir(exist_ok=True)
    spec_res = importlib.resources.files("docxmgr.data.templates") / f"{tpl_name}.toml"
    spec_path = target / "templates" / "base.toml"
    spec_path.write_text(spec_res.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    collector = Collector()
    spec = load_spec(spec_path, collector)
    if spec is None:
        return finish(collector, ns, command="init")
    sha = build_docx(spec, target / "templates" / "base.docx")

    subs = {
        "{{id}}": pid,
        "{{title}}": ns.title,
        "{{profile}}": prof,
        "{{template_sha}}": sha,
        "{{date}}": date.today().isoformat(),
    }
    root = importlib.resources.files("docxmgr.data.scaffold." + ("zh" if zh else "en"))
    count = 0
    for rel, entry in _walk(root):
        out = target / rel
        rel_posix = rel.replace("\\", "/")
        owned = rel_posix in OWNED or rel_posix.split("/", 1)[0] in OWNED_DIRS
        if entry.name.endswith(".tmpl"):
            dest = out.with_name(out.name[: -len(".tmpl")])
            dest_posix = rel_posix[: -len(".tmpl")]
            owned_tmpl = dest_posix in OWNED
            # 只有 document.toml 属于 init 拥有；README.md 等一旦存在就不动
            if dest.exists() and not (ns.force and owned_tmpl):
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            text = entry.read_text(encoding="utf-8")
            for k, v in subs.items():
                text = text.replace(k, v)
            dest.write_text(text, encoding="utf-8", newline="\n")
        elif not out.exists() or (ns.force and owned):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(entry.read_bytes())
        count += 1
    note(ns, f"已初始化项目 {pid} → {target}（{count} 个文件；模板 sha256 {sha[:12]}…）")
    note(ns, "下一步：docxmgr lint && docxmgr build")
    return OK
