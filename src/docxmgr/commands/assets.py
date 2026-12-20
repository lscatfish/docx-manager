"""docxmgr assets：资源清单的查看、预检与依赖导出（任务书 brief.md:85、:110）。

三个子命令：
- list   按项目/章列出依赖：每张图被哪个部件的哪一行引用，磁盘上是什么状态
- check  依赖预检：跑一遍资产对账并输出诊断（与 lint 报的是同一套）
- deps   资源依赖清单：供人/脚本消费的 JSON，含一条"最小补拉"命令（只拉缺的，不拉全库）

--markdown-only：只读 Markdown，不碰磁盘。新人没拉 LFS、甚至还没有素材目录时也能先知道要哪些东西。
默认只用本地：不 clone、不拉全库、不联网、不读仓库凭据。
"""

from __future__ import annotations

import argparse
import sys

from ..commands import note
from ..diagnostics import Collector, emit
from ..exitcodes import CONFIG, DIAGNOSTICS, OK
from ..project import load_project

STATE_ZH = {
    "ok": "就绪",
    "pointer": "LFS 指针（本体未拉取）",
    "missing": "不存在",
    "unregistered": "未登记",
}


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("assets", help="资源清单：list / check / deps")
    sub2 = p.add_subparsers(dest="assets_cmd", metavar="{list,check,deps}")
    for name, help_ in (
        ("list", "按项目/章列出图片依赖及其在磁盘上的状态"),
        ("check", "依赖预检：资产对账并输出诊断"),
        ("deps", "资源依赖清单（JSON）：含只拉缺的那些的最小补拉命令"),
    ):
        sp = sub2.add_parser(name, help=help_)
        sp.add_argument(
            "--markdown-only",
            action="store_true",
            help="只读 Markdown，不碰磁盘：不检查文件是否存在、是否为 LFS 指针",
        )
        sp.add_argument("--part", action="append", default=[], help="只看指定部件（可重复）")
        sp.set_defaults(handler=run, needs_project=True, assets_sub=name)
    p.set_defaults(handler=run, needs_project=True, assets_sub=None)


def _docs(project):
    from ..md.parser import parse_markdown

    docs = []
    for part in project.manifest.parts:
        if part.source:
            src = (project.root / part.source).resolve()
            if src.is_file():
                docs.append(
                    (part, parse_markdown(src.read_text(encoding="utf-8"), file=part.source))
                )
    return docs


def _state(f) -> str:
    if not f.exists:
        return "missing"
    if f.is_pointer:
        return "pointer"
    if f.entry is None:
        return "unregistered"
    return "ok"


def run(ns: argparse.Namespace) -> int:
    cmd = ns.assets_sub
    if cmd is None:
        print(
            "用法：docxmgr [--format text|json] assets {list,check,deps} [--markdown-only] [--part ID]",
            file=sys.stderr,
        )
        return CONFIG
    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None or c.has_error:
        # 配置 / 清单本身的 error：退出码 3（与 lint / build / list / deps 一致）。
        # 以前 check 例外——带着配置 error 继续跑，最后按诊断退出 1，和别的命令不一致。
        emit(c, fmt=ns.format, command="assets")
        if project is not None and cmd != "check" and not ns.quiet:
            # check 的诊断就在上面 emit 出来的内容里，不必再指路；list / deps 给一句去处。
            # 以前对三个子命令都说"用 docxmgr assets check 看详情"——对 check 自己说是自指，
            # 而且 --quiet 也压不住它。
            print("错误：项目配置有 error（用 docxmgr lint 看详情）", file=sys.stderr)
        return CONFIG

    from ..assets import check_assets

    docs = _docs(project)
    partial = False
    if ns.part:
        wanted = set(ns.part)

        def name_of(p) -> str:
            return p.id or p.role  # cover / toc 这类部件没有 id，用角色名

        matched = [p for p in project.manifest.parts if name_of(p) in wanted]
        no_source = [name_of(p) for p in matched if p.source is None]
        if no_source or not matched:
            # --part toc：toc 是角色名，这个部件本身没有 Markdown 源文件——不是"没匹配到"
            msg = (
                f"错误：--part {', '.join(no_source)} 是没有 Markdown 源文件的部件，不是图片依赖的来源"
                if no_source
                else "错误：--part 没有匹配到任何部件（部件 ID 见 document.toml 的 [[parts]]）"
            )
            print(msg, file=sys.stderr)
            return CONFIG
        docs = [(p, d) for p, d in docs if name_of(p) in wanted]
        partial = True  # 只看了部分部件："清单里谁没人用"没法回答

    if ns.markdown_only:
        report = _usage_only(docs, project)
    else:
        report = check_assets(project, docs, c, judge_unused=not partial)
    report.partial = partial

    if ns.markdown_only:
        note(
            ns,
            "仅看 Markdown：不检查文件是否存在、是否为 LFS 指针（去掉 --markdown-only 做完整预检）",
        )
    if partial:
        note(ns, "只看了所选部件：没判定哪些资产没人用（去掉 --part 看全项目）")

    # 三个子命令的输出各自成形——以前都把整个 _extra() 塞进 JSON，三者逐字相同。
    if cmd == "check":
        # check = 诊断（text / json / github 三种格式都有意义）
        emit(c, fmt=ns.format, command="assets")
        return DIAGNOSTICS if c.has_error else OK

    if cmd == "list":
        # list = 谁引用了什么
        if ns.format == "json":
            emit(
                c,
                fmt="json",
                command="assets",
                extra={"assets": _extra(report, ns, project)["assets"]},
            )
            return OK
        _print_list(ns, report, project)
        return OK

    # deps = 依赖清单 + 只拉缺的那条命令。诊断归 check 管：这里给 emit 一个空 collector，
    # 免得依赖清单里再重复一遍诊断（以前三个子命令的 JSON 因此逐字相同）。
    ex = _extra(report, ns, project)
    if ns.format == "json":
        emit(Collector(), fmt="json", command="assets", extra=ex)
        return OK
    # github 格式只对诊断有意义；list / deps 没有诊断可标注，退回文本（以前输出为空）
    _print_deps(ns, report, project)
    return OK


def _usage_only(docs, project):
    """只读 Markdown：只收集"谁引用了什么"，不碰磁盘。复用 check_assets 的路径解析规则。"""
    from ..assets import AssetReport, _figures, _rel

    report = AssetReport()
    base_is_file = getattr(project.manifest, "assets_path_base", "file") == "file"
    am = getattr(project, "assets", None)
    for part, doc in docs:
        if getattr(part, "source", None) is None:
            continue
        part_dir = (project.root / part.source).resolve().parent
        for fig in _figures(doc):
            src = fig.src_path
            if "://" in src or src.startswith("data:"):
                continue
            p = ((part_dir if base_is_file else project.root) / src).resolve()
            try:
                p.relative_to(project.root.resolve())
            except ValueError:
                continue
            rel = _rel(p, project.root)
            report.used_by.setdefault(rel, []).append((fig.src.file, fig.src.line_start))
            if am is not None and rel in am.by_path:
                report.by_id[am.by_path[rel].id] = None  # type: ignore[assignment]
    return report


def _extra(report, ns, project) -> dict:
    am = getattr(project, "assets", None)
    items = []
    for rel in sorted(report.used_by):
        f = report.facts.get(rel)
        e = (f.entry if f is not None else None) or (
            am.by_path.get(rel) if am is not None else None
        )
        items.append(
            {
                "path": rel,
                "asset_id": e.id if e is not None else None,
                "used_by": [{"file": fn, "line": ln} for fn, ln in report.used_by[rel]],
                "state": _state(f) if f is not None else "unknown",
                "media_type": f.media_type if f is not None else None,
                "pointer_size": f.pointer_size if f is not None else None,
                "license": e.license if e is not None else None,
            }
        )
    # 待补拉的两类：LFS 指针；缺失但项目 .gitattributes 声明了它走 LFS（check 对后者也建议拉取，
    # 以前这里却只收指针——两个子命令自相矛盾）。lfs_tracked 的事实由对账层记在 fact 上，
    # 这边不另算，免得两边再分叉。
    need = sorted(
        i["path"]
        for i in items
        if i["state"] == "pointer"
        or (i["state"] == "missing" and getattr(report.facts.get(i["path"]), "lfs_tracked", False))
    )
    registered_unused = sorted(
        e.path
        for e in (am.entries if am is not None else [])
        if e.path.replace("\\", "/") not in report.used_by
    )
    if report.partial:
        registered_unused = []  # 只看了部分部件：不能说谁没人用
    return {
        "markdown_only": bool(ns.markdown_only),
        "partial": report.partial,
        "assets": items,
        "registered_unused": registered_unused,
        "need_pull": need,
        "pull_command": ('git lfs pull --include="' + ",".join(need) + '"') if need else None,
    }


def _print_list(ns, report, project) -> None:
    am = getattr(project, "assets", None)
    if not report.used_by:
        note(ns, "Markdown 没有引用任何图片。")
        return
    by_part: dict[str, list[tuple[str, tuple[str, int]]]] = {}
    for rel in sorted(report.used_by):
        for fn, ln in report.used_by[rel]:
            by_part.setdefault(fn, []).append((rel, (fn, ln)))
    print(f"图片依赖（按部件；共 {len(report.used_by)} 个文件，{len(by_part)} 个部件引用）")
    for fn in sorted(by_part):
        print(f"{fn}")
        for rel, (_, ln) in sorted(by_part[fn], key=lambda x: (x[1][1], x[0])):
            f = report.facts.get(rel)
            e = (f.entry if f is not None else None) or (
                am.by_path.get(rel) if am is not None else None
            )
            aid = f"  asset {e.id}" if e is not None else "  （未登记）"
            # "未登记"已在 aid 里说过，不再重复；就绪的也不啰嗦——只标出有问题的状态
            state = _state(f) if f is not None else ""
            st = f"  [{STATE_ZH[state]}]" if state in ("pointer", "missing") else ""
            print(f"  :{ln:<4} {rel}{aid}{st}")
    unused = [
        e
        for e in (am.entries if am is not None else [])
        if e.path.replace("\\", "/") not in report.used_by
    ]
    if report.partial:
        unused = []  # 只看了部分部件：不能说谁没人用
        note(ns, "只看了所选部件：没判定哪些资产没人用（去掉 --part 看全项目）")
    if unused:
        print("清单里登记但没人引用：")
        for e in unused:
            print(f"  asset {e.id}  {e.path}")


def _print_deps(ns, report, project) -> None:
    ex = _extra(report, ns, project)
    print(f"图片依赖 {len(ex['assets'])} 个；清单里没人引用的 {len(ex['registered_unused'])} 个")
    if ex["need_pull"]:
        print(f"需要补拉 {len(ex['need_pull'])} 个 LFS 对象（只拉这些，不拉全库）：")
        print(f"  {ex['pull_command']}")
    elif not ns.markdown_only:
        print("没有待补拉的 LFS 对象。")
    if ex["registered_unused"]:
        print("没人引用（可从清单移除，或确认是否该被某张图用到）：")
        for p in ex["registered_unused"]:
            print(f"  {p}")
