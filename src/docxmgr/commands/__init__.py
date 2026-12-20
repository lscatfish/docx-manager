"""子命令注册与公共辅助。"""

from __future__ import annotations

import argparse
from collections.abc import Callable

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


def finish(
    collector: Collector, ns: argparse.Namespace, *, command: str, extra: dict | None = None
) -> int:
    emit(collector, fmt=ns.format, command=command, extra=extra)
    return DIAGNOSTICS if collector.has_error else OK


def note(ns: argparse.Namespace, msg: str) -> None:
    if not ns.quiet and ns.format == "text":
        print(msg)


Handler = Callable[[argparse.Namespace], int]
