"""docxmgr versions（阶段 5 实现；当前为占位）。"""

from __future__ import annotations

import argparse

from . import stubs


def register(sub: argparse._SubParsersAction) -> None:
    stubs.register_versions(sub)
