"""lint：源稿级检查（只报告，不改字）。H8：默认只读；``--fix`` 只做确定性修订且先给 diff。

架构：每个规则族是一个 ``check_*(ctx) -> None``，向 ctx.collector 加 Diagnostic。
规则是否生效由项目决议后的级别决定（``project.rules[rule_id].level``）；off 的不跑，warn/info 不改退出码。
解析/编号阶段已产生的诊断（词法扫描、XREF/UNRESOLVED、DUP-ID）直接复用，不重复检查。
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from . import rules_builtin
from .diagnostics import Collector, Diagnostic, Location, Severity
from .md.attrs import known_variants, validate_attrs
from .md.model import (
    Attrs,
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
    Span,
    Src,
    Table,
    Text,
    iter_spans,
    plain_text,
)
from .md.numbering import number_project
from .md.parser import ALONE_ATTR_RE, parse_markdown
from .project import Project
from .rules import get


@dataclass
class LintContext:
    project: Project
    collector: Collector
    profile_data: dict
    docs: list[tuple[object, Document]] = field(default_factory=list)
    rules: dict = field(default_factory=dict)  # rule_id -> EffectiveRule
    _fonts: set[str] | None = field(default=None, repr=False)  # 模板字体集合（小写），首次用到时读

    def active(self, rule_id: str) -> Severity | None:
        """返回生效级别；off 或 planned 返回 None（不跑）。"""
        eff = self.rules.get(rule_id)
        if eff is None:
            return None
        lvl = eff.level
        if lvl == "off" or rules_builtin.STATUS.get(rule_id) != "active":
            return None
        return lvl

    def template_fonts(self) -> set[str]:
        """基准模板里声明的字体（小写）。读不到模板就是空集——没有依据，MD/ATTR-FONT-UNKNOWN 不判。"""
        if self._fonts is None:
            from .assets import project_fonts

            self._fonts = project_fonts(self.project)
        return self._fonts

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

    # 属性诊断（ADR 009）：build_project 已经报过（verify --build）就不重复
    attrs_checked = getattr(project, "_attrs_checked", False)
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
        if not attrs_checked:
            _attr_rules(ctx, doc)
    _manifest_rules(ctx)
    # 资产对账（清单 ↔ 磁盘 ↔ Markdown）：跨部件收集引用，所以放在逐文件循环之后。
    # 资产事实类规则（MISSING / LFS-POINTER / …）统一由它报，渲染层不再重复报。
    from .assets import check_assets

    # verify --build 里 build_project 已经对全部部件对过账（同一 project 对象）：不重复
    if not getattr(project, "_assets_checked", False):
        check_assets(project, parts, collector)
    return collector


def report_attr_diagnostics(project, parts, collector) -> None:
    """属性诊断（ADR 009 §4）：build 不跑 lint，但要报同一批属性问题——有 error 就不写产物（H9）。

    与 lint 共用 ``_attr_rules``（含词法层的 MD/ATTR-SUSPECT），所以级别也按项目决议走：lint 放过的，
    build 不会拦。跑过之后在 project 上做记号：``verify --build`` 先 build 再 lint，两边读的是同一批文件，
    不记号就会每条报两遍。
    """
    ctx = LintContext(
        project=project,
        collector=collector,
        profile_data=project.profile.data,
        docs=list(parts),
        rules=project.rules,
    )
    for _part, doc in parts:
        _attr_rules(ctx, doc)
    project._attrs_checked = True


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
    "MD/ATTR-SUSPECT": Severity.WARN,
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
    "MD/ATTR-SUSPECT": (
        "花括号组像属性但不是合法的属性组，已按文字处理",
        "属性写成 {#id .变体 键=值}：项之间用空格，键值用 = 不用 :",
    ),
    "MATH/TAG-NOT-ALLOWED": ("手写公式编号 \\tag{}", "删除 \\tag，用 $$ {#eq:id}"),
    "TEXT/TRAILING-SPACE": ("行尾空格", "删除"),
    "MD/LEGACY-EMBED": ("旧式嵌入 ![[…]]", "改为 ![题注](路径){#fig:id}"),
}


def _forward_lex(ctx: LintContext, doc: Document) -> None:
    for rid, line, col, snippet in doc.lex:
        if rid == "MD/ATTR-SUSPECT":
            continue  # 在 _attr_rules 里转发：build 也要报这一条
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
        # 片段里的文字也是标题文字：不能只看顶层节点（[x]{.hei} 没有自己的 text）
        text = plain_text(b.children).strip()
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

# ---- 机械性 TEXT 规则（来源：阶段 0 E15 旧实现 clean_spaces() 的 17 条主规则；见 docs/stage-0/survey-build.md §6）----
# 全部"只报告"；--fix 只做确定性子集（见 commands/lint.py FIXES）。
# 中文破折号应为"——"。一字线"—"作连接号是合法的（GB/T 15834—2011）：范围号"2012—2023年"、相关项
# "比例—积分"、表格里表示"无"。破折号的语境是解释说明，两侧有停顿——所以：两侧都紧贴非标点字符的不报
# （代价：把破折号误写成紧贴的一字线"这个设计—而不是那个—才对"会漏报；但反过来把连接号"改对"成"——"
# 是写坏稿子，宁可漏报）。任一侧是标点 / 空白 / 行首尾才报。
# 以前 (?<!—)—(?!—) 把全部一字线都报，且规则 fixable——--fix 会把 "2012—2023" 改成 "2012——2023"
# （真实项目 7 条全是误报）。一个正则写不清"任一侧是停顿"，用函数逐个看。
_PUNCT = set("，。、；：！？（）()「」『』“”\"'《》〈〉【】…-|*#>[]")
EM_DASH = "—"
_SEV_RANK = {Severity.INFO: 0, Severity.WARN: 1, Severity.ERROR: 2}


def find_single_dash(t: str) -> tuple[re.Match, bool] | None:
    """返回 (单个 —, 是否破折号语境)；没有返回 None。

    破折号语境（True）：两侧至少一侧是停顿（标点 / 空白 / 行首尾）——error。
    紧贴的一字线（False）：多半是连接号（比例—积分），也可能把破折号写错了（他说—好—的）——机械分不清，
    降为 warn 让人看，不自动改。数字—数字（2012—2023 年）是范围号、表格里独占一格是"无"（GB/T 1.1）：都不算。
    "——" 的成员不算。
    """
    for i, ch in enumerate(t):
        if ch != EM_DASH:
            continue
        prev = t[i - 1] if i > 0 else ""
        nxt = t[i + 1] if i + 1 < len(t) else ""
        if prev == EM_DASH or nxt == EM_DASH:
            continue  # "——" 的成员
        if _is_empty_cell(t, i):
            continue  # 表格里表示"无"
        if prev.isdigit() and nxt.isdigit():
            continue  # 范围号
        m = re.match(r"—", t[i : i + 1])
        return (m, True) if (_is_pause(prev) or _is_pause(nxt)) else (m, False)
    return None


def _is_empty_cell(t: str, i: int) -> bool:
    """t[i] 是 "—"，且它独占一个表格单元格（前后只有空白和竖线）。"""
    j = i
    while j > 0 and t[j - 1].isspace():
        j -= 1
    k = i + 1
    while k < len(t) and t[k].isspace():
        k += 1
    return (j == 0 or t[j - 1] == "|") and (k == len(t) or t[k] == "|")


def _is_pause(ch: str) -> bool:
    return ch == "" or ch.isspace() or ch in _PUNCT


ELLIPSIS_DOTS = re.compile(r"(?<!\.)\.{3}(?!\.)|。{2,}")  # 中文省略号应为"……"
RANGE_HYPHEN = re.compile(
    r"(?<![A-Za-z0-9.,/-])\d[\d,.]*\s?[-–]\s?\d[\d,.]*\s?(?:mm|cm|m|kg|g|N|kN|V|mV|A|mA|W|kW|s|ms|min|h|Hz|kHz|MHz|GHz|°C|℃|K|Pa|kPa|MPa|bar|rad|%)(?![A-Za-z0-9-])"
)  # 后顾只排 ASCII 字母数字：Python 的 \w 含汉字，会把紧贴汉字的"范围120-130"拒掉
CAPTION_NUM_GAP = re.compile(r"^(?:图|表|附图|附表)\s?\d+(?:\.\d+)*[A-Za-z]?\s*\S")
# 同理不用 \w：紧贴汉字的"共12345个"要能报（子代理实测漏报）
LONG_NUMBER = re.compile(r"(?<![A-Za-z0-9_.,/#-])\d{5,}(?![A-Za-z0-9_.,/#-])")
NUMBER_UNIT = re.compile(
    r"(?<![A-Za-z])(?<![A-Za-z]-)(\d+(?:\.\d+)?)(\s*)([A-Za-z°℃%μµ]+)"
)  # 数值 + 空隙 + 单位。整数要整体匹配（\d+）：若只配最后一位，前一位必是数字，后顾断言会永远失败。
# 前面是 ASCII 字母时不算（标识符 x1y）；前面是"字母-连字符"时不算（型号 FC-3K、FC-3kV）。
# 裸连字符允许（负数 -25 ℃），小数点允许（0.5 %）。


def _text_mechanics(ctx: LintContext, doc: Document, b: Block, n: Text) -> None:
    """机械性文字规范：每条都是"看到什么就报什么"，不改写。位置精确到段落首行。"""
    t = n.text
    if not t.strip():
        return
    loc = Location(file=doc.path, line=getattr(getattr(b, "src", None), "line_start", None))
    text_cfg = ctx.profile_data.get("text", {})
    units = set(text_cfg.get("units", []))

    def hit(
        rid: str,
        m: re.Match,
        msg: str,
        *,
        expected=None,
        suggestion=None,
        cap: Severity | None = None,
    ):
        if lvl := ctx.active(rid):
            # cap：这类命中最多只到 cap（如紧贴的一字线可能是连接号——降为 warn 让人看，不当 error 阻断构建）；
            # 用户显式设得更低（info / off）则尊重
            if cap is not None and _SEV_RANK[lvl] > _SEV_RANK[cap]:
                lvl = cap
            ctx.collector.add(
                Diagnostic(
                    rid,
                    lvl,
                    f"{msg}：{m.group(0)!r}",
                    expected=expected,
                    suggestion=suggestion,
                    location=loc,
                    context=t[max(0, m.start() - 10) : m.end() + 10],
                )
            )

    if (d := find_single_dash(t)) is not None:
        m, is_break = d
        if is_break:
            hit("TEXT/DASH", m, "中文破折号应为两个", expected="——", suggestion="把单个 — 改为 ——")
        else:
            hit(
                "TEXT/DASH",
                m,
                "单个 — 两侧紧贴文字：若是破折号应为两个，若是连接号（比例—积分）则不用改",
                expected="—— 或保留",
                suggestion="人判断；不要自动改（会把连接号改错）",
                cap=Severity.WARN,
            )
    if m := ELLIPSIS_DOTS.search(t):
        hit(
            "TEXT/ELLIPSIS",
            m,
            "中文省略号应为'……'",
            expected="……",
            suggestion="把 ... 或 。。。 改为 ……",
        )
    if (m := CAPTION_NUM_GAP.search(t)) and (
        isinstance(b, (Figure, FigureGroup))
        or (isinstance(b, Table) and b.caption and n in list(b.caption))
    ):
        # 只查题注段（图/表题注文本），不查正文里"图3.1"（那是 LITERAL-REF）
        body = m.group(0)
        num = re.match(r"^(?:图|表|附图|附表)\s?\d+(?:\.\d+)*[A-Za-z]?", body).group(0)
        rest = body[len(num) :]
        if rest.startswith("  ") or not rest.startswith(" ") or re.search(r"\s", num):
            hit(
                "TEXT/CAPTION-SPACING",
                m,
                "题注编号与标题之间应恰好一个空格",
                expected=f"{num} 标题",
            )
    if m := RANGE_HYPHEN.search(t):
        hit(
            "TEXT/RANGE-TILDE",
            m,
            "量值范围应用'～'",
            expected="120～130",
            suggestion="把 - 或 – 改为 ～",
        )
    for m in LONG_NUMBER.finditer(t):
        s = m.group(0)
        # 排除：年份(1900-2100 四位)、标准号/版本号/文件名/引用键里的数字、小数部分
        before = t[max(0, m.start() - 2) : m.start()]
        after = t[m.end() : m.end() + 1]
        if re.search(r"[A-Za-z_./\\#-]$", before) or after in (".", "/", "-", "_", "X", "x"):
            continue
        if len(s) == 4 and 1900 <= int(s) <= 2100:
            continue
        min_digits = int(text_cfg.get("grouping_min_digits", 5))
        if len(s) >= min_digits and "," not in s:
            hit(
                "TEXT/NUMBER-GROUPING",
                m,
                f"≥{min_digits} 位整数应用英文逗号每三位分组",
                expected=f"{int(s):,}",
            )
    no_space = set(
        text_cfg.get("no_space_after_number", ["%", "°", "‰"])
    )  # ℃ 不在此列：数字与 ℃ 之间留一个空格（阶段 0 规则 11）
    space_after = set(text_cfg.get("space_after_number", []))
    for m in NUMBER_UNIT.finditer(t):
        num, gap, unit = m.group(1), m.group(2), m.group(3)
        if unit in no_space:
            # % ° ℃ 前不留空格：只报"有空格"的（10% 是对的，10 % 才报）
            if gap:
                hit("TEXT/SPACE-UNIT", m, f"数值与 {unit} 之间不留空格", expected=f"{num}{unit}")
        elif unit in space_after:
            # profile 明确要求留空格的单位（zh 的 °C）：25°C 报，25 °C 不报
            if not gap:
                hit(
                    "TEXT/SPACE-UNIT",
                    m,
                    f"数值与单位 {unit} 之间应有一个空格",
                    expected=f"{num} {unit}",
                )
            elif len(gap) > 1:
                hit(
                    "TEXT/SPACE-UNIT",
                    m,
                    f"数值与单位 {unit} 之间恰好一个空格（多了）",
                    expected=f"{num} {unit}",
                )
        elif unit in units:
            # 一般字母单位前恰好一个空格：120ms 报，120 ms 不报
            if not gap:
                hit(
                    "TEXT/SPACE-UNIT",
                    m,
                    f"数值与单位 {unit} 之间应有一个空格",
                    expected=f"{num} {unit}",
                )
            elif len(gap) > 1:
                hit(
                    "TEXT/SPACE-UNIT",
                    m,
                    f"数值与单位 {unit} 之间恰好一个空格（多了）",
                    expected=f"{num} {unit}",
                )


def _para_level_text(ctx: LintContext, doc: Document, b: Block) -> None:
    """段落级判定（PARA-LENGTH、HARD-WRAP）：每段只判一次。

    不能放在按文本节点调用的 _text_mechanics 里：硬折行的段落天然有 ≥2 个文本节点，会重复上报
    （子代理实测同一处报了两条一模一样的 HARD-WRAP）。
    """
    if not isinstance(b, Para) or not getattr(b, "src", None):
        return
    loc = Location(file=doc.path, line=b.src.line_start)
    text = plain_text(b.children)
    if lvl := ctx.active("TEXT/PARA-LENGTH"):
        max_chars = int(ctx.profile_data.get("text", {}).get("max_para_chars", 400))
        if len(text) > max_chars:
            ctx.collector.add(
                Diagnostic(
                    "TEXT/PARA-LENGTH",
                    lvl,
                    f"段落 {len(text)} 字，超过 {max_chars}",
                    location=loc,
                )
            )
    # 段落的源行范围 [line_start, line_end)（line_end 不含）。段落属性独占一行时（正文\n{…}），
    # 那一行是语法不是正文：不算进"硬折行"的行数
    end = b.src.line_end - 1  # 段落正文最后一行（含）
    if (
        b.attrs is not None
        and doc.lines
        and end >= b.src.line_start
        and ALONE_ATTR_RE.fullmatch(doc.lines[end - 1])
        and doc.lines[end - 1].strip()[1:-1].strip() == b.attrs.raw.strip()
    ):
        end -= 1
    if (lvl := ctx.active("TEXT/HARD-WRAP")) and end > b.src.line_start and doc.lines:
        # 只看段落自己的行。以前多切了一行（把段落之后紧跟的表格行 / 列表行也数进来），
        # 单行段落后面直接跟表格就被误报成"跨 2 行硬折行"
        wrapped = [
            ln
            for ln in doc.lines[b.src.line_start - 1 : end]
            if ln.strip() and not ln.rstrip().endswith(("  ", "\\"))
        ]
        if len(wrapped) >= 2 and any(
            not ln.lstrip().startswith(("-", "*", "1.", ">", "|")) for ln in wrapped
        ):
            ctx.collector.add(
                Diagnostic(
                    "TEXT/HARD-WRAP",
                    lvl,
                    f"段落跨 {len(wrapped)} 行硬折行（一段一逻辑块，利于 diff）",
                    location=loc,
                    suggestion="合并成一行；或按语义拆成多段",
                )
            )


def _inline_rules(ctx: LintContext, doc: Document) -> None:
    # 同一文档已由词法报了 MD/UNSUPPORTED-REF-IMAGE（![a][b]）时，不再对同一片段重复报 MD/INLINE-IMAGE
    lex_rids = {rid for rid, *_ in doc.lex}
    for b in doc.blocks:
        _para_level_text(ctx, doc, b)
        nodes = _inlines_of(b)
        for n in nodes:
            if isinstance(n, Text):
                _text_rules(ctx, doc, b, n)
                _text_mechanics(ctx, doc, b, n)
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
    """块里的顶层行内节点。行内片段（Span）要展开：片段里的文字就是正文，TEXT / XREF 规则照常查。"""

    def top(nodes):
        out = []
        for n in nodes:
            if isinstance(n, Span):
                out += top(n.children)
            else:
                out.append(n)
        return out

    if isinstance(b, (Heading, Para)):
        return top(b.children)
    if isinstance(b, Figure):
        return top(b.caption)
    if isinstance(b, FigureGroup):
        return top(b.caption) + [n for f in b.items for n in top(f.caption)]
    if isinstance(b, Table):
        out = top(b.caption or [])
        for row in [*b.header, *b.rows]:
            for cell in row:
                out += top(cell.children)
        return out
    if isinstance(b, ListBlock | Quote):
        out = []
        for item in b.items:
            for ib in item if isinstance(item, list) else [item]:
                out += _inlines_of(ib)
        return out
    return []


def _text_rules(ctx: LintContext, doc: Document, b: Block, n: Text) -> None:
    t = n.text
    if not t.strip():
        return
    # 位置精确到所属段落首行。曾经这里降级成文件级（"调用方拿不到块"），结果 XREF/LITERAL-REF、
    # TEXT/QUOTE-STRAIGHT 等一批规则没有行号——任务书要求"lint 有位置"，这是实打实的缺口。
    loc = Location(file=doc.path, line=getattr(getattr(b, "src", None), "line_start", None))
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
            # 片段里的文字也是题注文字：不能只看顶层节点（[x]{.hei} 没有自己的 text）
            cap = plain_text(f.caption).strip()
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
            # width / height 的写法在 _attr_rules 里和其他属性键一起校验（报 STRUCT/FIG-BAD-WIDTH）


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
                for n in cell.children:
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
            first = plain_text(nxt.children).strip()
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


# ---------------- 属性（ADR 009）----------------


def _walk_attrs(blocks) -> Iterator[tuple[Attrs, str, Src | None]]:
    """全部属性组 → (属性组, 位置, 位置来源)。位置是 md.attrs.WHITELIST 的键。"""
    for b in blocks:
        if isinstance(b, Heading | Para):
            if b.attrs is not None:
                yield b.attrs, "heading" if isinstance(b, Heading) else "paragraph", b.attrs.src
            yield from _span_attrs(b.children, b.src)
        elif isinstance(b, Figure):
            yield from _figure_attrs(b)
        elif isinstance(b, FigureGroup):
            if b.caption_attrs is not None:
                yield b.caption_attrs, "caption", b.caption_attrs.src
            yield from _span_attrs(b.caption, b.src)
            for f in b.items:
                yield from _figure_attrs(f)
        elif isinstance(b, Table):
            if b.caption_attrs is not None:
                yield b.caption_attrs, "caption", b.caption_attrs.src
            yield from _span_attrs(b.caption or [], b.caption_src or b.src)
            for row in [*b.header, *b.rows]:
                for cell in row:
                    if cell.attrs is not None:
                        yield cell.attrs, "cell", cell.attrs.src
                    yield from _span_attrs(cell.children, b.src)
        elif isinstance(b, Equation):
            if b.attrs is not None:
                yield b.attrs, "equation", b.attrs.src
        elif isinstance(b, ListBlock | Quote):
            yield from _walk_attrs(
                x for item in b.items for x in (item if isinstance(item, list) else [item])
            )


def _figure_attrs(f: Figure) -> Iterator[tuple[Attrs, str, Src | None]]:
    if f.attrs is not None:
        yield f.attrs, "image", f.attrs.src
    yield from _span_attrs(f.caption, f.src)


def _span_attrs(nodes, src) -> Iterator[tuple[Attrs, str, Src | None]]:
    for span in iter_spans(nodes):
        yield span.attrs, "span", span.attrs.src or src


def _attr_rules(ctx: LintContext, doc: Document) -> None:
    """ADR 009 §4 的属性诊断：每个属性组按所在位置查白名单与取值（md.attrs.validate_attrs）。

    词法层的 MD/ATTR-SUSPECT 也在这里转发而不放在 _forward_lex：build 不跑 lint 的其余部分，但要报
    同一批属性诊断（report_attr_diagnostics），两者共用这一个函数就不会漏、也不会重。
    位置：块级属性组报到组所在的那一行；行内片段拿不到精确行，报所属块的首行（和其他行内诊断一致）。
    """
    for rid, line, col, snippet in doc.lex:
        if rid != "MD/ATTR-SUSPECT":
            continue
        if lvl := ctx.active(rid):
            msg, sug = LEX_MESSAGES[rid]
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
    if not any(ctx.active(r) for r in ATTR_RULES):
        return
    variants = known_variants(ctx.profile_data)
    fonts = ctx.template_fonts()
    for attrs, position, src in _walk_attrs(doc.blocks):
        problems = validate_attrs(attrs, position, variants=variants, fonts=fonts)
        if not problems:
            continue
        loc = Location(file=doc.path, line=src.line_start if src is not None else None)
        for p in problems:
            if lvl := ctx.active(p.rule_id):
                ctx.collector.add(
                    Diagnostic(
                        p.rule_id,
                        lvl,
                        p.message,
                        expected=p.expected,
                        location=loc,
                        context=p.item,
                        fixable=get(p.rule_id).fixable,
                    )
                )


# 校验时可能报出的规则：全部关掉就不必走一遍（字体集合也不用读模板）
ATTR_RULES = (
    "MD/ATTR-UNKNOWN-KEY",
    "MD/ATTR-BAD-VALUE",
    "MD/ATTR-UNKNOWN-VARIANT",
    "MD/ATTR-VARIANT-KIND",
    "MD/ATTR-FONT-UNKNOWN",
    "MD/ATTR-EXPLICIT",
    "STRUCT/FIG-BAD-WIDTH",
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
