"""docxmgr template：build（规格→docx）/ check（样式映射核对）/ measure（测量参考文档）/ show。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import rules_builtin  # noqa: F401
from ..commands import finish, note
from ..diagnostics import Collector, Diagnostic, Location
from ..exitcodes import OK, USAGE
from ..rules import get
from ..template.build import build_docx, load_spec


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("template", help="排版基准模板：生成、核对、测量")
    gp = p.add_subparsers(dest="template_cmd", metavar="ACTION", required=True)
    q = gp.add_parser("build", help="由 template.toml 生成 .docx")
    q.add_argument("spec", type=Path, help="模板规格 .toml")
    q.add_argument("-o", "--output", type=Path, required=True, help="输出 .docx 路径")
    q.set_defaults(handler=build, needs_project=False)
    q = gp.add_parser("check", help="核对 profile 样式映射与模板是否匹配")
    q.add_argument("--docx", type=Path, help="模板 .docx（默认项目的基准模板）")
    q.add_argument("--profile", help="内置 profile 名或 .toml 路径（默认项目生效的 profile）")
    q.set_defaults(handler=check, needs_project=False, needs_project_if_no_args=True)
    q = gp.add_parser("measure", help="测量参考 .docx 的有效格式，产出 template.toml 草稿")
    q.add_argument("docx", type=Path, help="参考文档（只读）")
    q.add_argument("-o", "--output", type=Path, help="草稿输出路径（默认 stdout）")
    q.add_argument("--max-paras", type=int, default=60, help="最多列出多少个有代表性的段落")
    q.set_defaults(handler=measure, needs_project=False)
    q = gp.add_parser("show", help="列出模板 .docx 的样式与页面设置")
    q.add_argument("docx", type=Path)
    q.set_defaults(handler=show, needs_project=False)


def build(ns: argparse.Namespace) -> int:
    c = Collector()
    spec = load_spec(ns.spec, c)
    if spec is None:
        return finish(c, ns, command="template build")
    sha = build_docx(spec, ns.output)
    if ns.format == "json":
        import json

        print(json.dumps({"output": str(ns.output), "sha256": sha}, ensure_ascii=False))
    else:
        print(f"已生成 {ns.output}  sha256={sha}")
    return OK


def check(ns: argparse.Namespace) -> int:
    import docx

    c = Collector()
    if ns.docx is None and ns.profile is None:
        # 无显式参数时按项目模式解析 -C
        from ..cli import find_project_dir

        start = ns.project or Path.cwd()
        root = find_project_dir(start)
        if root is not None:
            ns.project_dir = root
    docx_path = ns.docx
    profile = None
    if getattr(ns, "project_dir", None) and (ns.docx is None or ns.profile is None):
        from ..project import load_project

        proj = load_project(ns.project_dir, c)
        if proj:
            profile = proj.profile
            docx_path = docx_path or proj.manifest.template_path
    if ns.profile:
        from .profile import _load

        profile = _load(ns.profile, c, ns)
    if profile is None or docx_path is None:
        print("错误：需要 --docx 与 profile（项目内运行或 --profile）", file=sys.stderr)
        return USAGE
    if not docx_path.is_file():
        print(f"错误：模板文件不存在 {docx_path}", file=sys.stderr)
        return USAGE
    doc = docx.Document(str(docx_path))
    names = {s.name for s in doc.styles}
    styles = profile.data.get("styles", {})
    for key, style_name in sorted(styles.items()):
        if style_name not in names:
            c.add(
                Diagnostic(
                    "DOCX/STYLE-MISSING",
                    get("DOCX/STYLE-MISSING").default,
                    f"样式键 {key!r} 映射到 {style_name!r}，模板中不存在",
                    expected=f"模板含样式 {style_name!r}",
                    suggestion="在 templates/base.toml 的 [[styles]] 补一个同名样式后重新 template build",
                    location=Location(file=str(docx_path), part="word/styles.xml"),
                )
            )
    unused = sorted(names - set(styles.values()))
    return finish(c, ns, command="template check", extra={"unused_styles": unused})


def measure(ns: argparse.Namespace) -> int:
    from ..template.measure import measure_document

    c = Collector()
    result = measure_document(ns.docx, max_paras=ns.max_paras)
    if ns.output:
        ns.output.write_text(result, encoding="utf-8", newline="\n")
        note(ns, f"已写出 {ns.output}")
    else:
        sys.stdout.write(result)
    return OK if not c.has_error else 1


def show(ns: argparse.Namespace) -> int:
    import docx

    doc = docx.Document(str(ns.docx))
    sec = doc.sections[0]
    print(
        f"页面：{sec.page_width.mm:.1f} × {sec.page_height.mm:.1f} mm；边距 上{sec.top_margin.mm:.1f} 下{sec.bottom_margin.mm:.1f} 左{sec.left_margin.mm:.1f} 右{sec.right_margin.mm:.1f}"
    )
    for s in sorted(doc.styles, key=lambda x: x.name):
        if s.type in (1, 2):
            extra = ""
            if s.type == 1:
                pf = s.paragraph_format
                extra = f" | {pf.alignment} before={pf.space_before.pt if pf.space_before else 0} after={pf.space_after.pt if pf.space_after else 0} line={pf.line_spacing}"
            print(
                f"{(s.type == 1 and 'P') or 'C'} {s.name:28s} {s.font.name} {s.font.size.pt if s.font.size else '-'} bold={s.font.bold}{extra}"
            )
    return OK
