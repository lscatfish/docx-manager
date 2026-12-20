"""docxmgr schema：导出各配置文件的 JSON Schema（供编辑器）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..commands import note
from ..exitcodes import OK


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("schema", help="导出配置 JSON Schema")
    gp = p.add_subparsers(dest="schema_cmd", metavar="ACTION", required=True)
    q = gp.add_parser("export", help="导出 JSON Schema 文件")
    q.add_argument("-o", "--output", type=Path, help="输出目录（默认 stdout 逐个打印）")
    q.add_argument(
        "--only",
        choices=("document", "profile", "assets", "references", "template"),
        help="只导出一个",
    )
    q.set_defaults(handler=export, needs_project=False)
    q = gp.add_parser("list", help="列出可导出的 schema")
    q.set_defaults(handler=list_schemas, needs_project=False)


def _schemas():
    from ..config.datafiles import ASSETS_SCHEMA, REFERENCES_SCHEMA
    from ..config.manifest import MANIFEST_SCHEMA
    from ..config.profile import PROFILE_SCHEMA
    from ..template.spec import TEMPLATE_SCHEMA

    return {
        "document": MANIFEST_SCHEMA,
        "profile": PROFILE_SCHEMA,
        "assets": ASSETS_SCHEMA,
        "references": REFERENCES_SCHEMA,
        "template": TEMPLATE_SCHEMA,
    }


def export(ns: argparse.Namespace) -> int:
    import json

    for name, schema in _schemas().items():
        if ns.only and ns.only != name:
            continue
        text = json.dumps(schema.to_json_schema(), ensure_ascii=False, indent=2) + "\n"
        if ns.output:
            ns.output.mkdir(parents=True, exist_ok=True)
            (ns.output / f"{name}.toml.schema.json").write_text(
                text, encoding="utf-8", newline="\n"
            )
        else:
            sys.stdout.write(text)
    note(ns, f"schema 已导出 → {ns.output}")
    return OK


def list_schemas(ns: argparse.Namespace) -> int:
    for name in _schemas():
        print(name)
    return OK
