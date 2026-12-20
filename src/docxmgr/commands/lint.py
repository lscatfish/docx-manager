"""docxmgr lint（阶段 3 实现完整规则；当前为占位）。"""

from __future__ import annotations

import argparse

from . import stubs


def register(sub: argparse._SubParsersAction) -> None:
    stubs.register_lint(sub)
