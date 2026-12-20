"""应用候选补丁（review apply）：默认 dry-run；显式批准才落盘；只改批准条目；应用前备份、应用后 lint+build。

任务书 brief.md:105：默认 dry-run，仅输出候选补丁和人工可读核对表，无冲突也不直接落盘。显式申请应用后
只改批准条目，再 lint、build 并留差异。……不默认删除旧版或覆写他人文件。

保守选择：
- 只有 ``candidate`` 能被批准；冲突 / 待处理 / 待人工 / 批注 / 纯格式被 --approve 一律拒绝（退出 1，不改任何文件）。
- 应用前把要改的源文件逐字节备份到 review/applied/<时间>-<incoming>/backup/；应用后写 applied.json（diff、
  批准了哪些、lint / build 结果）。
- 应用后 lint 或 build 有 error → 把源文件从备份还原，记录失败原因（不把项目留在坏状态）。
- Markdown 的改法：替换 = 把含 ``from`` 文本的那一整行换成 ``to``；插入 = 在 line 之后（或 after_heading 的节首）
  新增一行；删除 = 去掉那一行。只动这些行，不重排、不改别处。
"""

from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def read_source(f: Path) -> tuple[str, str]:
    """读源文件：``newline=""`` 保留原始换行，返回 (文本, 换行风格 "\r\n" 或 "\n")。"""
    raw = f.read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    eol = "\r\n" if b"\r\n" in raw else "\n"
    return text, eol


def write_source(f: Path, text: str, eol: str) -> None:
    """写回源文件：按原换行风格（text 里统一是 \n）。"""
    data = text.replace("\n", eol).encode("utf-8") if eol != "\n" else text.encode("utf-8")
    f.write_bytes(data)


VERDICT_ZH = {
    "candidate": "候选",
    "conflict": "冲突",
    "pending": "待处理",
    "format_only": "纯格式修订",
    "comment": "批注",
    "needs_human": "待人工",
}


class ApplyRefused(Exception):
    """被 --approve 的条目里有不能应用的；message 说明是哪些、为什么。"""


def apply_items(project, compare: dict, approved: list[int]) -> dict:
    """把 compare 结果里编号为 approved（1 起）的候选应用到 Markdown。

    返回记录 dict（也用于写 applied.json）。不能应用的条目抛 ApplyRefused（此时什么都没改）。
    """
    items = compare["items"]
    bad = []
    chosen = []
    for n in approved:
        if n < 1 or n > len(items):
            bad.append(f"#{n}：没有这个编号（共 {len(items)} 条）")
            continue
        it = items[n - 1]
        if it["verdict"] != "candidate":
            bad.append(
                f"#{n}：是「{VERDICT_ZH.get(it['verdict'], it['verdict'])}」，不是候选——只有候选能应用"
            )
            continue
        if "patch" not in it or not it["patch"].get("file"):
            bad.append(f"#{n}：候选没有可定位的补丁（文件未知）")
            continue
        chosen.append((n, it))
    if bad:
        raise ApplyRefused("；".join(bad))
    root: Path = project.root
    # 按文件分组，逐文件改
    by_file: dict[str, list[tuple[int, dict]]] = {}
    for n, it in chosen:
        by_file.setdefault(it["patch"]["file"], []).append((n, it["patch"]))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = root / "review" / "applied" / f"{stamp}-{compare.get('incoming_id', 'in-?')}"
    backup_dir = run_dir / "backup"
    new_texts: dict[str, str] = {}
    old_texts: dict[str, str] = {}
    eols: dict[str, str] = {}
    diff_parts: list[str] = []
    for rel, patches in by_file.items():
        f = root / rel
        old, eol = read_source(f)
        lines = old.split("\n")
        # 从后往前改，行号不漂
        for n, p in sorted(patches, key=lambda x: -(x[1].get("line") or 0)):
            line = p.get("line")
            if line is None:
                raise ApplyRefused(f"#{n}：补丁没有行号")
            i = line - 1
            if i < 0 or i >= len(lines):
                raise ApplyRefused(f"#{n}：行号 {line} 超出 {rel} 的范围")
            cur = lines[i]
            if "from" in p:
                if p["from"] and p["from"] not in cur:
                    raise ApplyRefused(
                        f"#{n}：{rel}:{line} 现在的内容与候选时不一致（「{cur[:40]}」），源稿可能又改过了——请重新 review compare"
                    )
                lines[i] = p["to"]
            elif "insert" in p:
                text = p["insert"]
                if p.get("after_heading"):
                    lines.insert(i, "")  # 节首：在第一段前插入（空行 + 文本）
                    lines.insert(i, text)
                else:
                    lines.insert(i + 1, "")  # 段后：空行 + 新段
                    lines.insert(i + 1, text)
        new = "\n".join(lines)
        if new != old:
            old_texts[rel], new_texts[rel], eols[rel] = old, new, eol
            diff_parts.extend(
                difflib.unified_diff(
                    old.split("\n"), new.split("\n"), f"a/{rel}", f"b/{rel}", lineterm="", n=1
                )
            )
    if not new_texts:
        return {
            "approved": approved,
            "applied": [],
            "changed_files": [],
            "diff": "",
            "lint": None,
            "build": None,
            "note": "批准的候选没有改变任何文件",
        }
    # 备份 → 写入 → lint + build
    for rel in new_texts:
        dst = backup_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, dst)
    for rel, new in new_texts.items():
        write_source(root / rel, new, eols[rel])
    lint = _lint(root)
    build = _build(root)
    ok = lint["errors"] == 0 and build["exit"] == 0
    if not ok:
        for rel, old in old_texts.items():  # 回滚
            write_source(root / rel, old, eols[rel])
    record = {
        "schema_version": 1,
        "applied_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "incoming_id": compare.get("incoming_id"),
        "baseline_id": compare.get("baseline_id"),
        "approved": approved,
        "applied": [n for n, _ in chosen] if ok else [],
        "changed_files": sorted(new_texts) if ok else [],
        "diff": "\n".join(diff_parts) + "\n",
        "lint": lint,
        "build": build,
        "rolled_back": not ok,
        "note": ""
        if ok
        else "应用后 lint 或 build 有 error：源文件已从备份还原，项目回到应用前的状态。",
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "applied.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return record


def _lint(root: Path) -> dict:
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from docxmgr.cli import main; sys.exit(main())",
            "-C",
            str(root),
            "--format",
            "json",
            "lint",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        d = json.loads(r.stdout)
        errs = sum(1 for x in d.get("diagnostics", []) if x.get("severity") == "error")
    except ValueError:
        errs = -1
    return {"exit": r.returncode, "errors": errs}


def _build(root: Path) -> dict:
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from docxmgr.cli import main; sys.exit(main())",
            "-C",
            str(root),
            "--quiet",
            "build",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return {"exit": r.returncode, "stderr": r.stderr.strip()[-400:]}
