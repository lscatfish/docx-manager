"""TEXT/DASH 只报"当作破折号用的单个 —"（两侧至少一侧是停顿），不报一字线作连接号 / 范围号的合法用法。

GB/T 15834—2011：连接号的形式有一字线"—"（范围号"2012—2023 年"、相关项"比例—积分"）；破折号是"——"。
以前 (?<!—)—(?!—) 把全部一字线都报成破折号，且规则标 fixable——--fix 会把 "2012—2023" 改成 "2012——2023"
（真实项目 7 条全是误报：3 条范围号、2 条连接号、1 条表格里表示"无"）。

设计取舍：两侧都紧贴普通字符的一字线**不报**——它多半是连接号；把破折号误写成紧贴一字线的情形会漏报，
但反过来"改对"成"——"是写坏稿子，宁可漏报。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from docxmgr.lint import find_single_dash


def test_range_is_not_reported():
    assert find_single_dash("统计了2012—2023年的产量") is None


def test_attached_dash_is_flagged_as_maybe():
    # 紧贴的一字线：多半是连接号，也可能写错的破折号——机械分不清，标"非破折号语境"让 lint 降为 warn
    for t in ("速度环采用比例—积分控制", "齿条—辊传动", "他说—好—的"):
        d = find_single_dash(t)
        assert d is not None and d[1] is False, (t, d)


def test_real_break_dash_is_reported():
    for t in ("某值 — 另一值", "—开头", "结尾—", "结果（—）见下", "这个设计 —而不是那个— 才是"):
        d = find_single_dash(t)
        assert d is not None and d[1] is True and d[0].group(0) == "—", t


def test_double_dash_members_are_not_reported():
    assert find_single_dash("真正的破折号——两个") is None
    assert find_single_dash("设计——而不是那个——才是对的") is None


def test_table_empty_cell_dash_is_not_reported():
    # 表格里用 — 表示"无"（GB/T 1.1）：独占一格的不算
    row = "| 箱内气体质量/kg | — | 0.0180 | 0.0305 |"
    assert find_single_dash(row) is None, row
    # 但同一行里别的位置当作破折号用的单个 — 仍要报
    assert find_single_dash("| 备注 | 本机 — 而非他机 | — |") is not None


def test_attached_dash_is_warn_not_error(tmp_path: Path):
    import contextlib
    import io
    import json

    from helpers import _run, init_project

    root = init_project(tmp_path, title="紧贴一字线")
    md = next(iter(sorted((root / "body").glob("*.md"))))
    md.write_text(
        md.read_text(encoding="utf-8") + "\n速度环采用比例—积分控制。\n",
        encoding="utf-8",
        newline="\n",
    )
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _run(["--format", "json", "-C", str(root), "lint"])
    xs = [x for x in json.loads(buf.getvalue())["diagnostics"] if x["rule_id"] == "TEXT/DASH"]
    assert xs and all(x["severity"] == "warn" for x in xs), xs
