"""docxmgr profile：列出/查看内置 profile；打印合并后的有效配置。"""

from __future__ import annotations

import argparse

from ..commands import finish
from ..config.profile import builtin_profile_names, load_profile
from ..diagnostics import Collector
from ..exitcodes import CONFIG, OK


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("profile", help="查看 profile（规范包）")
    gp = p.add_subparsers(dest="profile_cmd", metavar="ACTION", required=True)
    q = gp.add_parser("list", help="列出内置 profile")
    q.set_defaults(handler=list_profiles, needs_project=False)
    q = gp.add_parser("show", help="显示 profile 内容（项目生效的，或 --name 指定的内置 profile）")
    q.add_argument("--name", help="内置 profile 名或 .toml 路径")
    q.add_argument("--section", help="只显示某个顶层节，如 numbering、styles、rules")
    q.set_defaults(handler=show, needs_project="auto")
    q = gp.add_parser("diff", help="比较两个 profile 的差异")
    q.add_argument("a", help="profile A：内置名或 .toml 路径")
    q.add_argument("b", help="profile B：内置名或 .toml 路径")
    q.set_defaults(handler=diff, needs_project=False)


def list_profiles(ns: argparse.Namespace) -> int:
    for n in builtin_profile_names():
        c = Collector()
        p = load_profile(name=n, path=None, collector=c, base_dir=None)
        if p is None:
            continue
        pd = p.data["profile"]
        print(f"{n:24s} v{pd['version']:8s} {pd['title']}  [{pd.get('language', '')}]")
    return OK


def _load(spec: str, c: Collector, ns):
    import pathlib

    if (
        (pathlib.Path.cwd() / spec).is_file()
        or "/" in spec
        or "\\" in spec
        or spec.endswith(".toml")
    ):
        return load_profile(
            name=None, path=pathlib.Path(spec), collector=c, base_dir=pathlib.Path.cwd()
        )
    return load_profile(name=spec, path=None, collector=c, base_dir=None)


def show(ns: argparse.Namespace) -> int:
    c = Collector()
    if ns.name:
        p = _load(ns.name, c, ns)
    elif getattr(ns, "project_dir", None):
        from ..project import load_project

        proj = load_project(ns.project_dir, c)
        p = proj.profile if proj else None
    else:
        print(
            "错误：请在项目目录内运行，或用 --name 指定内置 profile", file=__import__("sys").stderr
        )
        return CONFIG
    if p is None:
        return finish(c, ns, command="profile show")
    data = p.data if not ns.section else {ns.section: p.data.get(ns.section, {})}
    if ns.format == "json":
        import json

        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(_toml_like(data))
    return OK


def diff(ns: argparse.Namespace) -> int:
    c = Collector()
    pa, pb = _load(ns.a, c, ns), _load(ns.b, c, ns)
    if pa is None or pb is None:
        return finish(c, ns, command="profile diff")
    import tomli_w

    ta, tb = tomli_w.dumps(pa.data).splitlines(), tomli_w.dumps(pb.data).splitlines()
    import difflib

    for ln in difflib.unified_diff(ta, tb, fromfile=ns.a, tofile=ns.b, lineterm="", n=1):
        print(ln)
    return OK


def _toml_like(data: dict) -> str:
    import tomli_w

    return tomli_w.dumps(data).rstrip()
