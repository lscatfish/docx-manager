"""规则登记完整性：src 里引用的每个规则 ID 必须已登记；触发过的规则状态必须是 active。"""

from __future__ import annotations

import re
from pathlib import Path

from docxmgr import rules_builtin
from docxmgr.rules import REGISTRY

SRC = Path(__file__).parents[1] / "src" / "docxmgr"
RULE_ID_RE = re.compile(
    r'"((?:CFG|MD|STRUCT|XREF|MATH|TEXT|BIB|ASSET|DOCX|PDF|ENV|REVIEW)/[A-Z0-9-]+)"'
)


def _referenced_ids() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in SRC.rglob("*.py"):
        if p.name == "rules_builtin.py":
            continue
        for rid in RULE_ID_RE.findall(p.read_text(encoding="utf-8")):
            out.setdefault(rid, []).append(p.relative_to(SRC).as_posix())
    return out


def test_every_referenced_rule_is_registered():
    """渲染/解析代码里 Diagnostic("X/Y") 与 get("X/Y") 引用的 ID 必须已登记，否则运行时 KeyError → 退出 5。"""
    missing = {rid: files for rid, files in _referenced_ids().items() if rid not in REGISTRY}
    assert not missing, f"引用但未登记的规则（会在触发时崩溃）：{missing}"


def test_every_referenced_rule_has_active_status():
    """代码能触发的规则不能还标 planned——否则 rules list / error-codes.md 对用户撒谎。"""
    stale = {
        rid: rules_builtin.STATUS.get(rid)
        for rid in _referenced_ids()
        if rules_builtin.STATUS.get(rid) != "active"
    }
    assert not stale, f"已触发但仍标 {stale}（在 rules_builtin.ACTIVE_NOW 里加为 active）"


def test_all_registered_ids_in_status():
    assert set(rules_builtin.STATUS) == set(REGISTRY)


def test_rules_export_markdown_matches_registry():
    from docxmgr.commands.rules import export

    class NS:
        out_format = "markdown"
        output = None
        quiet = True
        format = "text"

    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert export(NS()) == 0
    text = buf.getvalue()
    for rid in REGISTRY:
        assert f"`{rid}`" in text, rid
