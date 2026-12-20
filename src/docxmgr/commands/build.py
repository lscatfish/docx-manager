"""docxmgr build（阶段 2 实现；当前为占位）。"""

from __future__ import annotations

import argparse

from . import stubs


def register(sub: argparse._SubParsersAction) -> None:
    stubs.register_build(sub)
