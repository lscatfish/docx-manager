"""docxmgr lint：源稿级检查。H8：默认只报告不改字；--fix 只做确定性修订且先给 diff。"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

from ..commands import note
from ..diagnostics import Severity, emit
from ..exitcodes import CONFIG, DIAGNOSTICS, OK
from ..lint import run_lint
from ..project import load_project


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("lint", help="源稿级检查（只报告，不改字）")
    p.add_argument(
        "--fix",
        action="store_true",
        help="应用确定性修订（去标题编号/\\tag、直引号→弯引号、去硬回车/尾空格/连续空格、HTML 实体→字符、半角标点→全角）；默认只报告",
    )
    p.add_argument("--dry-run", action="store_true", help="与 --fix 搭配：只打印 diff，不写文件")
    p.add_argument("--strict", action="store_true", help="warn 也视为失败（退出 1）")
    p.add_argument("--part", action="append", help="只检查指定部件（[[parts]].id，可重复）")
    p.set_defaults(handler=run, needs_project=True)


def run(ns: argparse.Namespace) -> int:
    from ..diagnostics import Collector

    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None:
        emit(c, fmt=ns.format, command="lint")
        return CONFIG
    only = set(ns.part) if ns.part else None
    if only:
        known = {p.id for p in project.manifest.parts}
        missing = only - known
        if missing:
            print(f"错误：未找到部件 {sorted(missing)}", file=sys.stderr)
            return CONFIG
    # 编号与交叉引用永远对全部部件做（否则跨部件引用会假报 UNRESOLVED）；其余检查只跑选中的
    run_lint(project, c, only_ids=only)

    # 配置/环境类 error（CFG/*、ENV/*）与内容类 error（MD/*、STRUCT/*…）分开退出：
    # 配置错 = 3（与 build 一致：配置没弄对，检查结果本身不可信）；内容错 = 1。
    config_only_error = c.has_error and all(
        d.rule_id.startswith(("CFG/", "ENV/")) for d in c.items if d.severity == Severity.ERROR
    )
    if config_only_error:
        emit(c, fmt=ns.format, command="lint")
        if ns.format == "text":
            print("错误：项目配置有 error，lint 结果不可信（先修配置）", file=sys.stderr)
        return CONFIG

    if ns.fix:
        before = c.count(Severity.ERROR) + c.count(Severity.WARN)
        applied = _apply_fixes(project, ns.dry_run, show_diff=ns.format == "text")
        if ns.dry_run:
            emit(
                c,
                fmt=ns.format,
                command="lint --fix --dry-run",
                extra={"fixes_applied": 0, "dry_run": True, "candidates": before},
            )
            if ns.format == "text":
                note(ns, f"将修订 {applied} 个文件（{before} 条诊断中可自动修的部分）")
            return OK
        # 真修了：**重新 lint**，报告剩下的（不可自动修的）。用户要的是"修完还剩什么"，不是"修前有什么"。
        c2 = Collector()
        run_lint(project, c2, only_ids=only)
        emit(
            c2,
            fmt=ns.format,
            command="lint --fix",
            extra={
                "fixes_applied": applied,
                "dry_run": False,
                "fixed_candidates": before,
                "remaining": c2.count(Severity.ERROR),
            },
        )
        if ns.format == "text":
            note(
                ns,
                f"已修订 {applied} 个文件；剩余 {c2.count(Severity.ERROR)} error, {c2.count(Severity.WARN)} warn",
            )
        return DIAGNOSTICS if c2.has_error else OK

    emit(c, fmt=ns.format, command="lint")
    failed = c.has_error or (ns.strict and c.has_warn)
    return DIAGNOSTICS if failed else OK


# ---------------- --fix：只做确定性修订 ----------------

# 每条：(rule_id, 正则, 替换)。公式/代码/链接/文献条目永远不碰（_fix_text 会跳过围栏与公式块）。
FIXES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "MD/HEADING-NUMBER-HANDWRITTEN",
        re.compile(r"^(#{1,6}\s+)(?:第?\d+(?:\.\d+)*[章、．.\s]+)"),
        r"\1",
    ),
    (
        "MATH/TAG-NOT-ALLOWED",
        re.compile(r"\\tag\{[^}]*\}"),
        "",
    ),  # 仅在 $$ 块内应用（见 _strip_tag）；此处保留供 active 集合判定
    ("TEXT/QUOTE-STRAIGHT", re.compile(r'"([^"\n]{1,80})"'), "“\\1”"),
    ("MD/UNSUPPORTED-ENTITY", re.compile(r"&amp;"), "&"),
    ("TEXT/PUNCT-FULLWIDTH", re.compile(r"([\u4e00-\u9fff]),(?=[\s\u4e00-\u9fff]|$)"), "\\1，"),
    (
        "TEXT/PUNCT-FULLWIDTH",
        re.compile(r"([\u4e00-\u9fff])\.(?=[\s\u4e00-\u9fff]|$)"),
        "\\1。",
    ),
    ("TEXT/PUNCT-FULLWIDTH", re.compile(r"([\u4e00-\u9fff]);(?=[\s\u4e00-\u9fff]|$)"), "\\1；"),
    ("TEXT/PUNCT-FULLWIDTH", re.compile(r"([\u4e00-\u9fff]):(?=[\s\u4e00-\u9fff]|$)"), "\\1："),
    ("TEXT/DOUBLE-SPACE", re.compile(r"([^\s]) {2,}(\S)"), r"\1 \2"),
    ("MD/UNSUPPORTED-HARD-BREAK", re.compile(r"[ ]{2,}\n"), "\n"),
    ("TEXT/TRAILING-SPACE", re.compile(r"[ \t]+$", re.M), ""),
    # 中英文之间不留空格（团队惯例）：只动"汉字 拉丁字母"，不碰数字/单位（与 lint 的掩码一致）
    ("TEXT/SPACE-ZH-EN", re.compile(r"([\u4e00-\u9fff]) +(?=[A-Za-z])"), r"\1"),
    ("TEXT/SPACE-ZH-EN", re.compile(r"(?<=[A-Za-z]) +(?=[\u4e00-\u9fff])"), ""),
    # 机械性标点/范围（阶段 0 E15）：全部确定性
    ("TEXT/DASH", re.compile(r"(?<!—)—(?!—)"), "——"),
    ("TEXT/ELLIPSIS", re.compile(r"(?<!\.)\.{3}(?!\.)"), "……"),
    (
        "TEXT/RANGE-TILDE",
        re.compile(
            r"(\d[\d,.]*)\s?[-–]\s?(?=\d[\d,.]*\s?(?:mm|cm|m|kg|g|N|kN|V|mV|A|mA|W|kW|s|ms|min|h|Hz|kHz|MHz|GHz|°C|℃|K|Pa|kPa|MPa|bar|rad|%)(?![\w-]))"
        ),
        r"\1～",
    ),
]
# BOM 与 TAB 不是正则替换，_fix_text 单独处理（见 _BOM / _TAB）
_BOM = "\ufeff"
_TAB = re.compile(r"\t")


def _profile_fixes(profile_data: dict) -> list[tuple[str, re.Pattern[str], str]]:
    """随 profile [text] 变化的确定性修订。不能写死在 FIXES 里（H6：核心不认识具体项目的单位惯例）。"""
    t = profile_data.get("text", {})
    out: list[tuple[str, re.Pattern[str], str]] = []
    for u in t.get("no_space_after_number", ["%", "°", "‰"]):
        u = re.escape(u)
        out.append(("TEXT/SPACE-UNIT", re.compile(rf"(\d) +(?={u}(?![A-Za-z]))"), r"\1"))
    for u in t.get("space_after_number", []):
        u = re.escape(u)
        out.append(("TEXT/SPACE-UNIT", re.compile(rf"(\d) +(?={u}(?![A-Za-z]))"), r"\1 "))
        out.append(("TEXT/SPACE-UNIT", re.compile(rf"(\d)(?={u}(?![A-Za-z]))"), r"\1 "))
    for u in t.get("units", []):
        if u in t.get("no_space_after_number", []) or u in t.get("space_after_number", []):
            continue
        ue = re.escape(u)
        out.append(
            (
                "TEXT/SPACE-UNIT",
                re.compile(rf"(?<![A-Za-z])(?<![A-Za-z]-)(\d) +(?={ue}(?![A-Za-z]))"),
                r"\1 ",
            )
        )
        out.append(
            (
                "TEXT/SPACE-UNIT",
                re.compile(rf"(?<![A-Za-z])(?<![A-Za-z]-)(\d)(?={ue}(?![A-Za-z]))"),
                r"\1 ",
            )
        )
    return out


def _apply_fixes(project, dry_run: bool, *, show_diff: bool = True) -> int:
    """对项目全部部件源文件应用确定性修订。返回改动文件数。"""
    changed = 0
    for part in project.manifest.parts:
        if not part.source:
            continue
        path: Path = (project.root / part.source).resolve()
        if not path.is_file():
            continue
        original = path.read_text(encoding="utf-8")
        fixed = _fix_text(original, project, path)
        if fixed != original:
            changed += 1
            if dry_run:
                if not show_diff:
                    continue
                diff = difflib.unified_diff(
                    original.splitlines(keepends=True),
                    fixed.splitlines(keepends=True),
                    fromfile=str(path),
                    tofile=str(path) + " (fixed)",
                    n=1,
                )
                sys.stdout.writelines(diff)
            else:
                path.write_text(fixed, encoding="utf-8", newline="\n")
    return changed


def _fix_text(text: str, project, path: Path) -> str:
    """只在"安全区"做替换：跳过围栏代码块、公式块、注释、链接目标、图片路径。"""
    active = {
        rid
        for rid in project.rules
        if getattr(project.rules[rid].level, "value", project.rules[rid].level) not in ("off",)
        and _is_fixable(rid)
    }
    # 随 profile 变化的单位间距修订（不能写死在 FIXES：H6）
    all_fixes = [*FIXES, *_profile_fixes(project.profile.data)]
    lines = text.split("\n")
    out: list[str] = []
    in_fence = False
    fence = ""
    in_math = False
    in_comment = False
    strip_tag = "MATH/TAG-NOT-ALLOWED" in active
    for li, ln in enumerate(lines):
        s = ln.rstrip("\r")
        if li == 0 and "MD/BOM" in active and s.startswith(_BOM):
            s = s[1:]
        if "MD/TAB" in active:
            s = _TAB.sub(" ", s)
        st = s.strip()
        if in_comment:
            if "-->" in st:
                in_comment = False
            out.append(s)
            continue
        if st.startswith("<!--") and "-->" not in st:
            in_comment = True
            out.append(s)
            continue
        if in_fence:
            if st.startswith(fence):
                in_fence = False
            out.append(s)
            continue
        if st.startswith("```") or st.startswith("~~~"):
            in_fence, fence = True, st[:3]
            out.append(s)
            continue
        if in_math:
            # 公式块内只做一件事：删 \tag{…}（确定性：编号由工具生成）
            if "$$" in st:
                in_math = False
                out.append(_strip_tag(s) if strip_tag else s)
            else:
                out.append(_strip_tag(s) if strip_tag else s)
            continue
        if st.startswith("$$"):
            if st.count("$$") < 2:
                in_math = True
                out.append(_strip_tag(s) if strip_tag else s)
            else:
                # 单行 $$ … $$：只删 \tag，其余不动
                out.append(_strip_tag(s) if strip_tag else s)
            continue
        # 保护区：链接/图片路径与 URL 原样
        protected: list[str] = []

        def _protect(m, _p=protected):
            _p.append(m.group(0))
            return f"\x00{len(_p) - 1}\x00"

        s2 = re.sub(r"!?\[[^\]]*\]\([^)]+\)", _protect, s)
        s2 = re.sub(r"https?://\S+", _protect, s2)
        s2 = re.sub(r"`[^`]+`", _protect, s2)
        # 行内公式 $…$ 与单行注释 <!-- … --> 也进保护区（\tag 只在 $$ 块里才改；注释永远不改）
        s2 = re.sub(r"(?<!\\)\$(?!\$)[^$\n]+?\$", _protect, s2)
        s2 = re.sub(r"<!--.*?-->", _protect, s2)
        # 属性块 {#fig:id width=600px}：是语法不是正文，里面的 600px / 100mm 绝不能当"数值+单位"改
        # （改成 "600 px" 解析器会读成无单位的 600 → 默认 mm，图会撑到两页宽；且 lint 根本没报它，违反 H8）
        s2 = re.sub(r"\{[^}\n]*\}", _protect, s2)
        for rid, pat, repl in all_fixes:
            if rid in active:
                s2 = re.sub(pat, repl, s2)
        for i, p in enumerate(protected):
            s2 = s2.replace(f"\x00{i}\x00", p)
        out.append(s2)
    return "\n".join(out)


def _is_fixable(rule_id: str) -> bool:
    from ..rules import get

    try:
        return get(rule_id).fixable
    except KeyError:
        return False


_TAG = re.compile(r"\\tag\{[^}]*\}")


def _strip_tag(line: str) -> str:
    """公式块内删 ``\\tag{…}``（可带前后空白，保留一个空格避免粘连）。"""
    new = _TAG.sub("", line)
    return (
        re.sub(r"[ \t]{2,}", " ", new).replace("$$ ", "$$ ").replace(" $$", " $$")
        if new != line
        else line
    )
