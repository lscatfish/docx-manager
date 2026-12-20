"""docxmgr 命令行入口（骨架，阶段 1 完善）。"""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docxmgr",
        description="Markdown 为唯一主稿的 Word 报告管理器",
    )
    parser.add_argument("--version", action="version", version="docx-manager 0.1.0")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
