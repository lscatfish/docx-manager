"""docxmgr rules：列出规则、解释生效级别与来源。"""

from __future__ import annotations

import argparse

from .. import rules_builtin  # noqa: F401
from ..commands import finish
from ..diagnostics import Collector, emit
from ..exitcodes import CONFIG, OK
from ..rules import REGISTRY
from ..rules_builtin import STATUS


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("rules", help="查看规则目录")
    gp = p.add_subparsers(dest="rules_cmd", metavar="ACTION", required=True)
    q = gp.add_parser("list", help="列出全部规则")
    q.add_argument("--area", help="只列某个 AREA（如 TEXT、DOCX）")
    q.add_argument("--all", action="store_true", help="包含未实现的规则（默认只列 active）")
    q.set_defaults(handler=list_rules, needs_project=False)
    q = gp.add_parser("describe", help="描述一条规则")
    q.add_argument("rule_id", metavar="RULE-ID")
    q.set_defaults(handler=describe, needs_project=False)
    q = gp.add_parser("explain", help="解释某规则在当前项目中的生效级别与来源层")
    q.add_argument("rule_id", metavar="RULE-ID")
    q.set_defaults(handler=explain, needs_project=True)
    q = gp.add_parser("export", help="导出规则目录（JSON 或 Markdown 表）")
    q.add_argument("--format", dest="out_format", choices=("json", "markdown"), default="markdown")
    q.add_argument("-o", "--output", help="输出文件（默认 stdout）")
    q.set_defaults(handler=export, needs_project=False)


def list_rules(ns: argparse.Namespace) -> int:
    rows = []
    for rid in sorted(REGISTRY):
        if not ns.all and STATUS.get(rid) != "active":
            continue
        if ns.area and not rid.startswith(ns.area + "/"):
            continue
        rows.append(rid)
    if ns.format == "json":
        import json

        print(
            json.dumps(
                [REGISTRY[r].__dict__ | {"status": STATUS.get(r)} for r in rows],
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return OK
    for rid in rows:
        rd = REGISTRY[rid]
        print(
            f"{rid:34s} {rd.default.value:5s} {rd.category:9s} {rd.layer:8s} {'fix' if rd.fixable else '   '} {rd.title}"
        )
    return OK


def describe(ns: argparse.Namespace) -> int:
    from ..rules import get

    try:
        rd = get(ns.rule_id)
    except KeyError as exc:
        print(str(exc), file=__import__("sys").stderr)
        return CONFIG
    print(f"{rd.rule_id} — {rd.title}")
    print(
        f"  默认级别：{rd.default.value}（最低 {rd.min_level.value}）  类别：{rd.category}  层：{rd.layer}  可修复：{'是' if rd.fixable else '否'}  状态：{STATUS.get(rd.rule_id)}"
    )
    print(f"  {rd.description}")
    if rd.params:
        print(f"  默认参数：{rd.params}")
    return OK


def explain(ns: argparse.Namespace) -> int:
    c = Collector()
    from ..project import load_project

    proj = load_project(ns.project_dir, c)
    if proj is None:
        return finish(c, ns, command="rules explain")
    # 项目配置有 error（如 CFG/RULE-LEVEL-LOCKED）时仍解析该规则，但必须把配置错误带给用户并以 3 退出
    config_errors = c.has_error
    try:
        eff = proj.rules[ns.rule_id]
    except KeyError:
        print(f"未知规则 {ns.rule_id}（docxmgr rules list）", file=__import__("sys").stderr)
        return CONFIG
    rd = REGISTRY[ns.rule_id]
    lvl = eff.level.value if hasattr(eff.level, "value") else eff.level
    if ns.format == "json":
        import json

        print(
            json.dumps(
                {
                    "rule_id": rd.rule_id,
                    "title": rd.title,
                    "level": lvl,
                    "origin": eff.origin,
                    "params": eff.params or rd.params,
                    "core_default": rd.default.value,
                    "category": rd.category,
                    "min_level": rd.min_level.value,
                    "config_diagnostics": [d.to_dict() for d in c.items],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"{rd.rule_id} — {rd.title}")
        print(f"  生效级别：{lvl}")
        print(f"  来源层　：{eff.origin}")
        print(f"  参数　　：{eff.params or rd.params or '{}'}")
        print(f"  核心默认：{rd.default.value}（类别 {rd.category}；最低 {rd.min_level.value}）")
        if c.items:
            emit(c, fmt=ns.format, command="rules explain")
    return CONFIG if config_errors else OK


def export(ns: argparse.Namespace) -> int:
    import json
    import sys

    lines = []
    if ns.out_format == "json":
        payload = [
            {
                "rule_id": r,
                "title": REGISTRY[r].title,
                "description": REGISTRY[r].description,
                "default": REGISTRY[r].default.value,
                "min_level": REGISTRY[r].min_level.value,
                "fixable": REGISTRY[r].fixable,
                "category": REGISTRY[r].category,
                "layer": REGISTRY[r].layer,
                "status": STATUS.get(r),
            }
            for r in sorted(REGISTRY)
        ]
        lines = [json.dumps(payload, ensure_ascii=False, indent=2)]
    else:
        lines.append("| 规则 ID | 标题 | 默认 | 最低 | 类别 | 层 | 可修复 | 状态 | 说明 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for r in sorted(REGISTRY):
            rd = REGISTRY[r]
            lines.append(
                f"| `{r}` | {rd.title} | {rd.default.value} | {rd.min_level.value} | {rd.category} | {rd.layer} | {'✓' if rd.fixable else ''} | {STATUS.get(r)} | {rd.description} |"
            )
    text = "\n".join(lines) + "\n"
    if ns.output:
        from pathlib import Path

        Path(ns.output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return OK
