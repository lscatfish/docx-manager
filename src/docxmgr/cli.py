"""docxmgr 命令行入口（argparse；子命令见 docs/cli.md）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from docx.opc.exceptions import PackageNotFoundError

from . import __version__
from .exitcodes import ENVIRONMENT, INTERNAL, OK
from .project import find_manifest


def build_parser() -> argparse.ArgumentParser:
    from . import commands

    p = argparse.ArgumentParser(
        prog="docxmgr",
        description=(
            "Markdown 为唯一主稿的 Word 报告管理器："
            "init / lint / build / verify / assets / review / versions / profile / rules / template / schema"
        ),
        epilog="退出码：0 通过；1 有 error；2 参数错误；3 配置无效；4 环境缺失；5 内部错误",
    )
    p.add_argument("--version", action="version", version=f"docx-manager {__version__}")
    p.add_argument(
        "-C",
        "--project",
        type=Path,
        default=None,
        metavar="DIR",
        help="项目目录（含 document.toml）；默认当前目录或向上查找",
    )
    p.add_argument(
        "--format",
        choices=("text", "json", "github"),
        default="text",
        help="诊断输出格式（默认 text）",
    )
    p.add_argument("--debug", action="store_true", help="内部错误时输出完整堆栈")
    p.add_argument("--quiet", action="store_true", help="只输出诊断与结果")

    sub = p.add_subparsers(dest="command", metavar="COMMAND")
    commands.register_all(sub)
    return p


def find_project_dir(start: Path) -> Path | None:
    """从 start 向上找 document.toml；找不到返回 None。"""
    cur = start.resolve()
    for candidate in [cur, *cur.parents]:
        if find_manifest(candidate) is not None:
            return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    if not ns.command:
        parser.print_help()
        return OK
    # 相对路径的基准：给了 -C 就是它（哪怕那个目录里没有 document.toml），否则 cwd
    ns.base_dir = (ns.project or Path.cwd()).resolve()
    try:
        mode = getattr(ns, "needs_project", False)
        if mode:
            start = ns.project or Path.cwd()
            root = find_project_dir(start)
            if root is None:
                if mode == "auto":
                    ns.project_dir = None  # 处理器自行决定是否需要项目
                else:
                    print(
                        f"错误：{start} 及其上级目录中没有 document.toml（docxmgr init 可创建）",
                        file=sys.stderr,
                    )
                    return 3
            else:
                ns.project_dir = root
        return ns.handler(ns)
    except KeyboardInterrupt:  # pragma: no cover
        return INTERNAL
    except (FileNotFoundError, PackageNotFoundError) as exc:
        # 环境前置条件缺失（模板/输入文件不存在或不是 .docx）按 ADR 006 归退出码 4，而不是内部错误 5
        print(
            f"错误：文件不存在或不是有效的 .docx：{getattr(exc, 'filename', None) or exc}",
            file=sys.stderr,
        )
        return ENVIRONMENT
    except (IsADirectoryError, PermissionError) as exc:
        print(f"错误：无法访问文件：{exc}", file=sys.stderr)
        return ENVIRONMENT
    except Exception as exc:
        if getattr(ns, "debug", False):
            raise
        import traceback

        print("内部错误（请用 --debug 重跑并附以下信息提交 issue）：", file=sys.stderr)
        traceback.print_exc()
        print(f"  {type(exc).__name__}: {exc}", file=sys.stderr)
        return INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
