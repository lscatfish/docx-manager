"""docxmgr review：审阅稿导出与来稿回收（阶段 5）。

本模块目前只实现 ``review export``（基线登记）。其余子命令（``import`` / ``list`` / ``apply``）
在后续叶子实现；现在注册了名字但明确拒绝，不假装成功。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from ..diagnostics import Collector, emit
from ..exitcodes import CONFIG, OK, USAGE
from ..project import load_project
from ..render.blocks import bookmark_name

SOURCE_SUFFIXES = {".md", ".toml"}


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("review", help="审阅稿导出与来稿回收")
    sp = p.add_subparsers(dest="review_sub")
    e = sp.add_parser("export", help="登记基线：绑定源稿、模板版本、产物与锚点")
    e.set_defaults(handler=run, needs_project=True, review_sub="export")
    for name in ("import", "list", "apply"):
        s = sp.add_parser(name, help=f"（阶段 5 后续叶子实现）{name}")
        s.set_defaults(handler=run, needs_project=True, review_sub=name)
    p.set_defaults(handler=run, needs_project=True, review_sub=None)


# --------------------------------------------------------------------------
# 基线登记
# --------------------------------------------------------------------------


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_files(root: Path) -> list[Path]:
    """参与构建的源文件：项目内所有 .md / .toml，排除 build/ 与 review/。"""
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0] in ("build", "review", ".git"):
            continue
        out.append(p)
    return out


def _git_state(root: Path) -> tuple[str | None, bool | None]:
    """(commit, dirty)：项目目录在 git 仓库里时给 commit 与是否有未提交改动；否则 (None, None)。"""
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        if r.returncode != 0:
            return None, None
        commit = r.stdout.strip() or None
        r2 = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--", "."],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        return commit, bool(r2.stdout.strip())
    except OSError, subprocess.TimeoutExpired:
        return None, None


def build_baseline(project, docx: Path, *, pages: int | None, anchors: dict[str, dict]) -> dict:
    """基线登记的内容（不写盘）。baseline_id 内容寻址：源文件哈希 + 模板哈希 + 产物哈希。"""
    root: Path = project.root
    files = [
        {"path": p.relative_to(root).as_posix(), "sha256": _sha(p)} for p in _source_files(root)
    ]
    commit, dirty = _git_state(root)
    tpl = project.manifest.template_path
    tpl_rel = tpl.relative_to(root).as_posix() if tpl.is_relative_to(root) else str(tpl)
    template = {
        "path": tpl_rel,
        "sha256": project.manifest.template_sha256 or (_sha(tpl) if tpl.is_file() else None),
    }
    docx_sha = _sha(docx)
    h = hashlib.sha256()
    for f in files:
        h.update(f["path"].encode() + b"\0" + f["sha256"].encode() + b"\n")
    h.update((template["sha256"] or "").encode() + b"\n")
    h.update(docx_sha.encode() + b"\n")
    baseline_id = "bl-" + h.hexdigest()[:12]
    return {
        "schema_version": 1,
        "baseline_id": baseline_id,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "project_id": project.manifest.project_id,
        "source": {"commit": commit, "dirty": dirty, "files": files},
        "template": template,
        "docx": {"sha256": docx_sha, "pages": pages, "bytes": docx.stat().st_size},
        "anchors": {k: anchors[k] for k in sorted(anchors)},
    }


def _export(ns: argparse.Namespace, c: Collector, project) -> int:
    root: Path = project.root
    docx = root / "build" / f"{project.manifest.project_id}.docx"
    if not docx.is_file():
        print(
            "错误：没有可登记的审阅稿（先 docxmgr build，再 review export——审阅稿必须对应真实产物）",
            file=sys.stderr,
        )
        return CONFIG
    # 锚点来自同一次构建：重新渲染到临时目录拿 anchors 不合适（产物可能与 build/ 里的不一致），
    # 所以从 docx 本身读书签名——书签就在产物里，这正是来稿回收将要用的事实源。
    anchors = _anchors_from_docx(docx, project)
    record = build_baseline(
        project, docx, pages=_pages_from_build_record(root, project), anchors=anchors
    )
    out_dir = root / "review" / record["baseline_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "baseline.json"
    out.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    emit(c, fmt=ns.format, command="review", extra={"baseline": record})
    if ns.format == "text":
        n_src = len(record["source"]["files"])
        src_desc = (
            f"commit {record['source']['commit'][:12]}"
            + ("（有未提交改动）" if record["source"]["dirty"] else "")
            if record["source"]["commit"]
            else "不在 git 仓库里（按每个文件的 sha256 登记）"
        )
        print(f"基线 {record['baseline_id']}  → {out}")
        print(f"  源稿 {n_src} 个文件，{src_desc}")
        print(f"  模板 {record['template']['path']}  sha256 {record['template']['sha256'][:12]}…")
        print(
            f"  审阅稿 sha256 {record['docx']['sha256'][:12]}…"
            + (f"，{record['docx']['pages']} 页" if record["docx"]["pages"] else "")
        )
        print(f"  锚点 {len(record['anchors'])} 个（稳定 ID → 书签名）")
    return OK


def _anchors_from_docx(docx: Path, project) -> dict[str, dict]:
    """产物 docx 里的书签名 ↔ 源稿的稳定 ID：{id: {bookmark, source, label}}。

    书签就在产物里（_Ref_<id>，':' 换成 '_'），来稿回收时靶它定位段落——不能靠媒体哈希或目录
    结构（WPS 往返会改写它们）。反推不了 ':' 的位置，所以用源稿的 ID 列表来对。
    只在源稿里有、docx 里没有的 ID 不记（没有书签就定位不到）。
    """
    import re
    import zipfile

    with zipfile.ZipFile(docx) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    names = set(re.findall(r'<w:bookmarkStart [^>]*w:name="(_Ref_[^"]+)"', xml))
    out = {}
    for sid, src, label in _source_anchors(project):
        name = bookmark_name(sid)  # 与渲染层同一个函数，别在这里猜规则
        if name in names:
            out[sid] = {"bookmark": name, "source": src, "label": label}
    return out


def _source_anchors(project) -> list[tuple[str, str, object]]:
    """源稿里所有带 ID 的顶层块：(稳定 ID, 源文件, 显示号)。

    解析 + 编号与 build_project 走同一条路（number_project），显示号才是构建时的那个——
    来稿回收的核对表里"第 3.1 节"比 ID 好认。带 ID 的块不会嵌在列表里。
    """
    from ..diagnostics import Collector
    from ..md.numbering import number_project
    from ..md.parser import parse_markdown

    parsed = []
    for part in project.manifest.parts:
        if part.source is None:
            continue
        f = project.root / part.source
        if f.is_file():
            parsed.append((part, parse_markdown(f.read_text(encoding="utf-8"), file=part.source)))
    number_project(parsed, project.profile, Collector())  # 编号诊断不进本次输出：build 已报过
    out = []
    for part, doc in parsed:
        for b in doc.blocks:
            bid = getattr(
                b, "id", None
            )  # Heading / Figure / FigureGroup / Table / Equation 都有 id
            if bid:
                out.append((bid, part.source, getattr(b, "label", None)))
    return out


def _pages_from_build_record(root: Path, project) -> int | None:
    rec = root / "build" / f"{project.manifest.project_id}.build.json"
    if not rec.is_file():
        return None
    try:
        return json.loads(rec.read_text(encoding="utf-8")).get("pages")
    except OSError, ValueError:
        return None


def run(ns: argparse.Namespace) -> int:
    cmd = getattr(ns, "review_sub", None)
    if cmd is None:
        print(
            "用法：docxmgr review {export}   （import / list / apply 将在后续阶段实现）",
            file=sys.stderr,
        )
        return USAGE
    if cmd != "export":
        print(f"docxmgr review {cmd}：未实现（阶段 5 后续叶子）", file=sys.stderr)
        return USAGE
    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None or c.has_error:
        emit(c, fmt=ns.format, command="review")
        if project is not None and not ns.quiet:
            print("错误：项目配置有 error（用 docxmgr lint 看详情）", file=sys.stderr)
        return CONFIG
    return _export(ns, c, project)
