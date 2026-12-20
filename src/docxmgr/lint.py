"""lint：源稿级检查（只报告，不改字）。H8：默认只读；``--fix`` 只做确定性修订且先给 diff。

架构：每个规则族是一个 ``check_*(ctx) -> None``，向 ctx.collector 加 Diagnostic。
规则是否生效由项目决议后的级别决定（``project.rules[rule_id].level``）；off 的不跑，warn/info 不改退出码。
解析/编号阶段已产生的诊断（词法扫描、XREF/UNRESOLVED、DUP-ID）直接复用，不重复检查。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import rules_builtin
from .diagnostics import Collector, Diagnostic, Location, Severity
from .md.model import (
    Block,
    Document,
    Equation,
    Figure,
    FigureGroup,
    Heading,
    ListBlock,
    Para,
    Quote,
    Raw,
    RawBlock,
    Table,
    Text,
)
from .md.numbering import number_project
from .md.parser import parse_markdown
from .project import Project
from .rules import get


@dataclass
class LintContext:
    project: Project
    collector: Collector
    profile_data: dict
    docs: list[tuple[object, Document]] = field(default_factory=list)
    rules: dict = field(default_factory=dict)  # rule_id -> EffectiveRule

    def active(self, rule_id: str) -> Severity | None:
        """返回生效级别；off 或 planned 返回 None（不跑）。"""
        eff = self.rules.get(rule_id)
        if eff is None:
            return None
        lvl = eff.level
        if lvl == "off" or rules_builtin.STATUS.get(rule_id) != "active":
            return None
        return lvl

    def report(
        self,
        rule_id: str,
        message: str,
        *,
        loc: Location | None = None,
        expected: str | None = None,
        suggestion: str | None = None,
        snippet: str | None = None,
        override_level: Severity | None = None,
    ) -> None:
        level = override_level or self.active(rule_id)
        if level is None:
            return
        self.collector.add(
            Diagnostic(
                rule_id,
                level,
                message,
                expected=expected,
                suggestion=suggestion,
                location=loc,
                context=snippet,
                fixable=get(rule_id).fixable,
            )
        )


def run_lint(
    project: Project,
    collector: Collector,
    *,
    parts: list[tuple[object, Document]] | None = None,
    only_ids: set[str] | None = None,
) -> Collector:
    """对项目全部部件跑 lint。``parts`` 可传入已解析结果（build/verify 复用）。

    编号与交叉引用永远对**全部**部件做（否则跨部件引用会假报 XREF/UNRESOLVED）；
    ``only_ids`` 只限制其余逐文件检查的范围。
    """
    profile_data = project.profile.data
    if parts is None:
        parts = []
        for part in project.manifest.parts:
            if part.source is None:
                continue
            src = (project.root / part.source).resolve()
            if src.is_file():
                parts.append(
                    (part, parse_markdown(src.read_text(encoding="utf-8"), file=part.source))
                )
    ctx = LintContext(
        project=project,
        collector=collector,
        profile_data=profile_data,
        docs=parts,
        rules=project.rules,
    )

    # 编号 + 交叉引用（产生 XREF/UNRESOLVED、XREF/UNKNOWN-KIND、STRUCT/DUP-ID）
    number_project(parts, project.profile, collector)

    for part, doc in parts:
        if only_ids is not None and part.id not in only_ids:
            continue
        _forward_lex(ctx, doc)
        _file_facts(ctx, doc)
        _headings(ctx, doc)
        _inline_rules(ctx, doc)
        _figure_rules(ctx, doc)
        _table_rules(ctx, doc)
        _equation_rules(ctx, doc)
        _raw_blocks(ctx, doc)
    _manifest_rules(ctx)
    return collector


# ---------------- 词法与文件事实转发 ----------------

LEX_LEVEL_DEFAULT = {
    "MD/BOM": Severity.INFO,
    "MD/CRLF": Severity.INFO,
    "MD/TAB": Severity.WARN,
    "MD/INDENTED-BLOCK": Severity.ERROR,
    "MD/UNSUPPORTED-HR": Severity.ERROR,
    "MD/UNSUPPORTED-STRIKE": Severity.ERROR,
    "MD/UNSUPPORTED-FOOTNOTE": Severity.ERROR,
    "MD/UNSUPPORTED-ENTITY": Severity.WARN,
    "MD/UNSUPPORTED-HARD-BREAK": Severity.WARN,
    "MD/UNKNOWN-EXTENSION": Severity.ERROR,
    "MATH/TAG-NOT-ALLOWED": Severity.ERROR,
    "TEXT/TRAILING-SPACE": Severity.WARN,
    "MD/LEGACY-EMBED": Severity.ERROR,
}

LEX_MESSAGES = {
    "MD/TAB": ("使用了制表符缩进", "用空格缩进"),
    "MD/INDENTED-BLOCK": ("4 空格缩进代码块不受支持", "用 ``` 围栏代码块"),
    "MD/UNSUPPORTED-HR": ("水平线不受支持", "删除；分节由角色决定，分页用 \\pagebreak"),
    "MD/UNSUPPORTED-STRIKE": ("删除线不受支持", "删除 ~~ 标记，或改写句子"),
    "MD/UNSUPPORTED-FOOTNOTE": ("脚注不受支持", "并入正文，或改为文献 [@key]"),
    "MD/UNSUPPORTED-ENTITY": ("HTML 实体", "直接写字符"),
    "MD/UNSUPPORTED-HARD-BREAK": ("硬换行（行尾两空格或反斜杠）", "写成一段，或拆成两段"),
    "MD/UNKNOWN-EXTENSION": ("未知扩展标记", "只使用 markdown-spec 列出的语法"),
    "MATH/TAG-NOT-ALLOWED": ("手写公式编号 \\tag{}", "删除 \\tag，用 $$ {#eq:id}"),
    "TEXT/TRAILING-SPACE": ("行尾空格", "删除"),
    "MD/LEGACY-EMBED": ("旧式嵌入 ![[…]]", "改为 ![题注](路径){#fig:id}"),
}


def _forward_lex(ctx: LintContext, doc: Document) -> None:
    for rid, line, col, snippet in doc.lex:
        msg, sug = LEX_MESSAGES.get(rid, (snippet, None))
        lvl = ctx.active(rid)
        if lvl is None:
            continue
        ctx.collector.add(
            Diagnostic(
                rid,
                lvl,
                f"{msg}：{snippet!r}",
                suggestion=sug,
                location=Location(file=doc.path, line=line, col=col),
                context=snippet,
                fixable=get(rid).fixable,
            )
        )


def _file_facts(ctx: LintContext, doc: Document) -> None:
    if doc.bom and (lvl := ctx.active("MD/BOM")):
        ctx.collector.add(
            Diagnostic(
                "MD/BOM",
                lvl,
                "文件开头有 UTF-8 BOM",
                suggestion="以 UTF-8（无 BOM）保存",
                location=Location(file=doc.path, line=1),
                fixable=get("MD/BOM").fixable,
            )
        )
    if doc.newline != "lf" and (lvl := ctx.active("MD/CRLF")):
        ctx.collector.add(
            Diagnostic(
                "MD/CRLF",
                lvl,
                f"换行符为 {doc.newline.upper()}（应为 LF）",
                suggestion="以 LF 保存（.gitattributes 已固定）",
                location=Location(file=doc.path, line=1),
                fixable=get("MD/CRLF").fixable,
            )
        )


# ---------------- 标题 ----------------

HANDWRITTEN_NUM = re.compile(r"^\s*(?:第?[0-9]+(?:\.[0-9]+)*[章、．.\s]|\([0-9]+\)|（[0-9]+）)")


def _headings(ctx: LintContext, doc: Document) -> None:
    max_depth = int(ctx.profile_data.get("heading", {}).get("max_depth", 4))
    prev_level = 0
    first_block_is_h1 = (
        bool(doc.blocks) and isinstance(doc.blocks[0], Heading) and doc.blocks[0].level == 1
    )
    for b in doc.blocks:
        if not isinstance(b, Heading):
            if (
                isinstance(b, (Para, Figure, FigureGroup, Table, Equation, ListBlock))
                and not first_block_is_h1
            ):
                break
            continue
        text = "".join(getattr(c, "text", "") for c in b.children).strip()
        loc = Location(file=doc.path, line=b.src.line_start)
        if not text and (lvl := ctx.active("MD/EMPTY-HEADING")):
            ctx.collector.add(Diagnostic("MD/EMPTY-HEADING", lvl, "标题文字为空", location=loc))
        if HANDWRITTEN_NUM.match(text) and (lvl := ctx.active("MD/HEADING-NUMBER-HANDWRITTEN")):
            ctx.collector.add(
                Diagnostic(
                    "MD/HEADING-NUMBER-HANDWRITTEN",
                    lvl,
                    f"手写标题编号：{text!r}",
                    expected="只写标题文字，编号自动生成",
                    suggestion=f"改为 # {HANDWRITTEN_NUM.sub('', text).strip()} {{#sec:id}}",
                    location=loc,
                    context=text,
                    fixable=get("MD/HEADING-NUMBER-HANDWRITTEN").fixable,
                )
            )
        if b.level > max_depth and (lvl := ctx.active("STRUCT/HEADING-DEPTH")):
            ctx.collector.add(
                Diagnostic(
                    "STRUCT/HEADING-DEPTH",
                    lvl,
                    f"标题层级 {b.level} 超过 max_depth={max_depth}",
                    location=loc,
                )
            )
        if prev_level and b.level > prev_level + 1 and (lvl := ctx.active("STRUCT/HEADING-SKIP")):
            ctx.collector.add(
                Diagnostic(
                    "STRUCT/HEADING-SKIP",
                    lvl,
                    f"标题层级跳跃：{prev_level} → {b.level}",
                    expected=f"最多到 {prev_level + 1} 级",
                    location=loc,
                )
            )
        if b.id and (lvl := ctx.active("STRUCT/ID-MALFORMED")):
            kind = b.id.split(":", 1)[0] if ":" in b.id else ""
            # 附录部件 H1 用 app:；其余标题用 sec:
            allowed = ("sec", "app") if b.level == 1 else ("sec",)
            if kind not in allowed:
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/ID-MALFORMED",
                        lvl,
                        f"标题 ID 应为 sec: 前缀：{{{b.id}}}",
                        expected="sec:<slug>",
                        location=loc,
                    )
                )
        prev_level = b.level


# ---------------- 行内 ----------------

LITERAL_REF = re.compile(
    r"(?:图|表|附表)\s?[A-Z]?\d+(?:\.\d+)*[a-z]?(?![-\d])|式\s?[（(]\s?[A-Z]?\d+(?:\.\d+)*[a-z]?\s?[)）]|第\s?\d+(?:\.\d+)+\s?节"
)
QUOTE_STRAIGHT = re.compile(r'"([^"\n]{1,80})"')
# 中英文之间留空格：只对"汉字 + 空格 + 拉丁字母"与"拉丁字母 + 空格 + 汉字"报；
# 数字与单位后的空格是正常写法（"大纲 4.1"、"r/min 低档"、"120 ms"），用 _UNIT_TAIL 掩掉。
SPACE_ZH_EN = re.compile(r"[\u4e00-\u9fff] +[A-Za-z]|[A-Za-z] +[\u4e00-\u9fff]")
_UNIT_TAIL = re.compile(r"([A-Za-z]+(?:/[A-Za-z]+)?) +(?=[\u4e00-\u9fff])")
_NUM_UNIT = re.compile(r"\d[\d,.]* ?[A-Za-z%/°℃]+")
PUNCT_HALF = re.compile(r"[\u4e00-\u9fff][,;:!?](?=[\s\u4e00-\u9fff]|$)")
DOUBLE_SPACE = re.compile(r"[^\s] {2,}\S")
PLACEHOLDER = re.compile(r"待写|待补|TODO|TBD|XXX|\[?\d+-[Xx]\]?|(?:图|表)\s?\d+-[Xx]")


def _inline_rules(ctx: LintContext, doc: Document) -> None:
    # 同一文档已由词法报了 MD/UNSUPPORTED-REF-IMAGE（![a][b]）时，不再对同一片段重复报 MD/INLINE-IMAGE
    lex_rids = {rid for rid, *_ in doc.lex}
    for b in doc.blocks:
        nodes = _inlines_of(b)
        for n in nodes:
            if isinstance(n, Text):
                _text_rules(ctx, doc, n)
            elif isinstance(n, Raw):
                rid = {
                    "html_inline": "MD/RAW-HTML",
                    "inline_image": "MD/INLINE-IMAGE",
                    "hardbreak": "MD/UNSUPPORTED-HARD-BREAK",
                }.get(n.kind, "MD/UNSUPPORTED-INLINE")
                if rid == "MD/INLINE-IMAGE" and "MD/UNSUPPORTED-REF-IMAGE" in lex_rids:
                    continue
                if lvl := ctx.active(rid):
                    ctx.collector.add(
                        Diagnostic(
                            rid,
                            lvl,
                            f"不支持的行内内容（{n.kind}）：{n.raw[:60]!r}",
                            location=Location(
                                file=doc.path, line=getattr(b, "src", None) and b.src.line_start
                            ),
                            context=n.raw,
                        )
                    )


def _inlines_of(b: Block) -> list:
    if isinstance(b, (Heading, Para)):
        return list(b.children)
    if isinstance(b, Figure):
        return list(b.caption)
    if isinstance(b, FigureGroup):
        return list(b.caption) + [n for f in b.items for n in f.caption]
    if isinstance(b, Table):
        out = list(b.caption or [])
        for row in [*b.header, *b.rows]:
            for cell in row:
                out += list(cell)
        return out
    if isinstance(b, ListBlock | Quote):
        out = []
        for item in b.items:
            for ib in item if isinstance(item, list) else [item]:
                out += _inlines_of(ib)
        return out
    return []


def _text_rules(ctx: LintContext, doc: Document, n: Text) -> None:
    t = n.text
    if not t.strip():
        return
    # 位置：文本节点不单独带行号；用所属段落（调用方无法直接拿到）——此处用文档级位置，lint 输出按文件聚合
    loc = Location(file=doc.path)
    if (lvl := ctx.active("TEXT/QUOTE-STRAIGHT")) and (m := QUOTE_STRAIGHT.search(t)):
        ctx.collector.add(
            Diagnostic(
                "TEXT/QUOTE-STRAIGHT",
                lvl,
                f"直引号：{m.group(0)!r}",
                expected="弯引号 “…”",
                suggestion="改为中文弯引号（可 --fix）",
                location=loc,
                context=m.group(0),
                fixable=True,
            )
        )
    if lvl := ctx.active("TEXT/SPACE-ZH-EN"):
        units = set(ctx.profile_data.get("text", {}).get("units", []))
        # 掩掉 "数字 单位" 与 "单位 中文"（单位来自 profile [text].units，或含 / 的复合单位如 r/min）
        masked = _NUM_UNIT.sub(lambda m: "\x00" * len(m.group(0)), t)
        masked = _UNIT_TAIL.sub(
            lambda m: (
                ("\x00" * len(m.group(0)))
                if (m.group(1) in units or "/" in m.group(1))
                else m.group(0)
            ),
            masked,
        )
        masked = re.sub(
            r"(?:图|表|式|附图|附表) ?[a-z](?![A-Za-z])", lambda m: "\x00" * len(m.group(0)), masked
        )
        if m := SPACE_ZH_EN.search(masked):
            raw = t[m.start() : m.end()]
            ctx.collector.add(
                Diagnostic(
                    "TEXT/SPACE-ZH-EN",
                    lvl,
                    f"中英文之间有空格：{raw!r}",
                    expected="中文与英文/数字之间不留空格（团队惯例，见 rule-registry）",
                    location=loc,
                    context=raw,
                )
            )
    if (lvl := ctx.active("TEXT/PUNCT-FULLWIDTH")) and (m := PUNCT_HALF.search(t)):
        ctx.collector.add(
            Diagnostic(
                "TEXT/PUNCT-FULLWIDTH",
                lvl,
                f"中文句子里用了半角标点：{m.group(0)!r}",
                suggestion="改为全角 ，；：！？",
                location=loc,
                context=m.group(0),
                fixable=True,
            )
        )
    if (lvl := ctx.active("TEXT/DOUBLE-SPACE")) and (m := DOUBLE_SPACE.search(t)):
        ctx.collector.add(
            Diagnostic(
                "TEXT/DOUBLE-SPACE",
                lvl,
                "连续多个空格",
                location=loc,
                context=m.group(0),
                fixable=True,
            )
        )
    if (lvl := ctx.active("XREF/LITERAL-REF")) and (m := LITERAL_REF.search(t)):
        ctx.collector.add(
            Diagnostic(
                "XREF/LITERAL-REF",
                lvl,
                f"手写显示号：{m.group(0)!r}",
                expected="交叉引用写 [@fig:id] / [@tab:id] / [@eq:id] / [@sec:id]",
                suggestion="改为 [@…] 引用（重排后显示号会自动同步）",
                location=loc,
                context=m.group(0),
            )
        )
    if (lvl := ctx.active("TEXT/PLACEHOLDER-TEXT")) and (m := PLACEHOLDER.search(t)):
        ctx.collector.add(
            Diagnostic(
                "TEXT/PLACEHOLDER-TEXT",
                lvl,
                f"占位/工作标记：{m.group(0)!r}",
                suggestion="补全内容或删除标记",
                location=loc,
                context=m.group(0),
            )
        )


# ---------------- 图 ----------------


def _figure_rules(ctx: LintContext, doc: Document) -> None:
    for b in doc.blocks:
        figs: list[Figure] = []
        if isinstance(b, Figure):
            figs = [b]
        elif isinstance(b, FigureGroup):
            figs = list(b.items)
            if not b.caption and (lvl := ctx.active("STRUCT/FIG-GROUP-WITHOUT-CAPTION")):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/FIG-GROUP-WITHOUT-CAPTION",
                        lvl,
                        "图组缺少总题（`: 题注 {#fig:id}`）",
                        location=Location(file=doc.path, line=b.src.line_start),
                    )
                )
            if len(figs) == 1 and b.caption and (lvl := ctx.active("STRUCT/FIG-CAPTION-BOTH")):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/FIG-CAPTION-BOTH",
                        lvl,
                        "单张图同时有 alt 题注和 `: 题注` 行；单图题注只写在 alt",
                        location=Location(file=doc.path, line=b.src.line_start),
                        suggestion="删除 `: 题注` 行，或补第二张子图成为图组",
                    )
                )
        for f in figs:
            cap = "".join(getattr(c, "text", "") for c in f.caption).strip()
            loc = Location(file=doc.path, line=f.src.line_start)
            if not cap and (lvl := ctx.active("STRUCT/FIG-WITHOUT-CAPTION")):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/FIG-WITHOUT-CAPTION",
                        lvl,
                        "图片 alt（题注）为空",
                        expected="![题注](路径)",
                        location=loc,
                    )
                )
            if f.id and not f.id.startswith("fig:") and (lvl := ctx.active("STRUCT/ID-MALFORMED")):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/ID-MALFORMED",
                        lvl,
                        f"图片 ID 应为 fig: 前缀：{f.id}",
                        expected="fig:<slug>",
                        location=loc,
                    )
                )
            if (
                (w := f.width)
                and not re.match(r"^\d+(\.\d+)?(mm|cm|px|%)?$", w)
                and (lvl := ctx.active("STRUCT/FIG-BAD-WIDTH"))
            ):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/FIG-BAD-WIDTH",
                        lvl,
                        f"图片宽度写法无法识别：{w!r}",
                        expected="如 100mm / 80% / 600px",
                        location=loc,
                    )
                )


# ---------------- 表 ----------------


def _table_rules(ctx: LintContext, doc: Document) -> None:
    for b in doc.blocks:
        if not isinstance(b, Table):
            continue
        loc = Location(file=doc.path, line=b.src.line_start)
        ncols = len(b.header[0]) if b.header else 0
        # markdown-it 会截断多出的单元格、补齐缺的：必须数源行的管道数
        raw_rows = b.raw_rows or []
        if b.caption is not None and raw_rows and raw_rows[-1].strip().startswith(":"):
            raw_rows = raw_rows[:-1]  # 末行是被剥出的表题，不是数据行
        for ri, raw in enumerate(raw_rows[1:], start=1):
            if set(raw.replace("|", "").strip()) <= {"-", ":", " "}:
                continue  # 分隔行
            cells = _count_cells(raw)
            if cells != ncols and (lvl := ctx.active("STRUCT/TABLE-COLUMN-COUNT")):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/TABLE-COLUMN-COUNT",
                        lvl,
                        f"表格第 {ri} 行有 {cells} 列，表头 {ncols} 列（解析器会静默截断多出的列、补齐缺的）",
                        expected=f"{ncols} 列",
                        location=Location(file=doc.path, line=b.src.line_start + ri),
                    )
                )
        if not b.header and (lvl := ctx.active("STRUCT/TABLE-NO-HEADER")):
            ctx.collector.add(
                Diagnostic("STRUCT/TABLE-NO-HEADER", lvl, "表格没有表头", location=loc)
            )
        if b.id and not b.id.startswith("tab:") and (lvl := ctx.active("STRUCT/ID-MALFORMED")):
            ctx.collector.add(
                Diagnostic(
                    "STRUCT/ID-MALFORMED",
                    lvl,
                    f"表格 ID 应为 tab: 前缀：{b.id}",
                    expected="tab:<slug>",
                    location=loc,
                )
            )
        for row in [*b.header, *b.rows]:
            for cell in row:
                for n in cell:
                    if (
                        isinstance(n, Raw)
                        and n.kind == "inline_image"
                        and (lvl := ctx.active("STRUCT/IMAGE-IN-TABLE"))
                    ):
                        ctx.collector.add(
                            Diagnostic(
                                "STRUCT/IMAGE-IN-TABLE",
                                lvl,
                                "表格单元格里放了图片",
                                expected="图组用连续图片行 + : 总题",
                                location=loc,
                            )
                        )
        # 表题与表之间不允许空行（解析后 caption 为 None 但紧随的 Para 以 ":" 开头 → CAPTION-DETACHED）
    for i, b in enumerate(doc.blocks[:-1]):
        nxt = doc.blocks[i + 1]
        if isinstance(b, Table) and b.caption is None and isinstance(nxt, Para):
            first = "".join(getattr(c, "text", "") for c in nxt.children).strip()
            if first.startswith(":") and (lvl := ctx.active("STRUCT/CAPTION-DETACHED")):
                ctx.collector.add(
                    Diagnostic(
                        "STRUCT/CAPTION-DETACHED",
                        lvl,
                        "表题与表格之间有空行，题注未附着",
                        suggestion="删除空行，让 `: 题注` 紧贴表格",
                        location=Location(file=doc.path, line=nxt.src.line_start),
                    )
                )


# ---------------- 公式 ----------------


def _equation_rules(ctx: LintContext, doc: Document) -> None:
    for b in doc.blocks:
        if not isinstance(b, Equation):
            continue
        loc = Location(file=doc.path, line=b.src.line_start)
        if not b.latex.strip() and (lvl := ctx.active("MATH/EMPTY")):
            ctx.collector.add(Diagnostic("MATH/EMPTY", lvl, "公式内容为空", location=loc))
        if "\\begin{aligned}" in b.latex and (lvl := ctx.active("MATH/ENV-FALLBACK")):
            ctx.collector.add(
                Diagnostic(
                    "MATH/ENV-FALLBACK",
                    lvl,
                    "aligned 环境会回退为 matrix，对齐可能丢失",
                    location=loc,
                )
            )
        if b.id and not b.id.startswith("eq:") and (lvl := ctx.active("STRUCT/ID-MALFORMED")):
            ctx.collector.add(
                Diagnostic(
                    "STRUCT/ID-MALFORMED",
                    lvl,
                    f"公式 ID 应为 eq: 前缀：{b.id}",
                    expected="eq:<slug>",
                    location=loc,
                )
            )


# ---------------- 原始块 ----------------


def _raw_blocks(ctx: LintContext, doc: Document) -> None:
    for b in doc.blocks:
        if isinstance(b, RawBlock):
            rid = "MD/RAW-HTML" if b.kind == "html_block" else "MD/UNSUPPORTED-BLOCK"
            if lvl := ctx.active(rid):
                ctx.collector.add(
                    Diagnostic(
                        rid,
                        lvl,
                        f"不支持的块（{b.kind}）：{b.raw.strip()[:60]!r}",
                        location=Location(file=doc.path, line=b.src.line_start),
                    )
                )


# ---------------- 清单级 ----------------


def _manifest_rules(ctx: LintContext) -> None:
    root = ctx.project.root
    listed = {(root / p.source).resolve() for p in ctx.project.manifest.parts if p.source}
    ignore = set(ctx.project.manifest.ignore or [])
    for md in root.rglob("*.md"):
        if any(
            part in ignore
            or str(md).replace("\\", "/").startswith(str(root / ig).replace("\\", "/"))
            for ig in ignore
            for part in [md.relative_to(root).parts[0]]
        ):
            continue
        if md.resolve() in listed or any(
            x in md.parts for x in ("build", "templates", ".scratch", "node_modules", ".git")
        ):
            continue
        if md.name.lower() == "readme.md":
            continue
        if lvl := ctx.active("MD/FILE-NOT-IN-MANIFEST"):
            ctx.collector.add(
                Diagnostic(
                    "MD/FILE-NOT-IN-MANIFEST",
                    lvl,
                    "Markdown 文件未在 document.toml 的 [[parts]] 登记，不参与构建",
                    expected="登记到 [[parts]].source",
                    location=Location(file=str(md.relative_to(root).as_posix()), line=1),
                )
            )


def _count_cells(raw: str) -> int:
    """数管道表一行有多少单元格：按未转义的 | 切，去掉首尾空串（首尾竖线可省）。"""
    import re

    parts = re.split(r"(?<!\\\\)\|", raw.strip())
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return len(parts)
