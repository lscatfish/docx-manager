"""子命令注册与公共辅助。"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from ..diagnostics import Collector, emit
from ..exitcodes import DIAGNOSTICS, OK


def register_all(sub: argparse._SubParsersAction) -> None:
    from .. import rules_builtin  # noqa: F401  注册内置规则
    from . import (
        assets,
        build,
        init,
        lint,
        profile,
        review,
        rules,
        schema,
        template,
        verify,
        versions,
    )

    for mod in (
        init,
        lint,
        build,
        verify,
        assets,
        review,
        versions,
        profile,
        rules,
        template,
        schema,
    ):
        mod.register(sub)


def add_project_flag(p: argparse.ArgumentParser) -> None:
    p.set_defaults(needs_project=True)


def resolve_path(ns: argparse.Namespace, p) -> Path | None:
    """命令行里的相对路径按 -C 的目录解析（没给 -C 就是 cwd）；绝对路径原样返回。

    以前 verify --docx build/x.docx、template build 的 spec/-o、build -o 都按 cwd 解析，而 lint/build 的源稿
    按项目目录——同一条命令里两种基准：`-C proj verify --docx build/a.docx` 报"不存在"（其实就在那）。
    基准由 cli.main 写进 ns.base_dir。
    """
    if p is None:
        return None
    p = Path(p)
    if p.is_absolute():
        return p
    return (getattr(ns, "base_dir", None) or Path.cwd()) / p


def finish(
    collector: Collector, ns: argparse.Namespace, *, command: str, extra: dict | None = None
) -> int:
    emit(collector, fmt=ns.format, command=command, extra=extra)
    return DIAGNOSTICS if collector.has_error else OK


def note(ns: argparse.Namespace, msg: str) -> None:
    if not ns.quiet and ns.format == "text":
        print(msg)


Handler = Callable[[argparse.Namespace], int]
