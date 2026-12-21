"""编号引擎：遍历项目全部部件，给标题/图/表/公式分配显示号，建立 ID → 节点映射，解析交叉引用。

显示号完全由 profile ``[numbering]`` / ``[heading]`` / ``roles.<role>`` 决定；Markdown 里只有 ID。
本模块只做语义计算，不碰 DOCX。

计数规则（zh 基线）：
- 标题：H1 = 章计数器 ``ch``（角色 ``numbered`` 为真时）；H2/H3 计数器 ``n``/``m``；``numbered_depth`` 以下不编号。
- 附录部件：H1 显示 ``附录{label}``（label 来自清单 ``[[parts]].label``）；其下编号用 ``{label}.{n}``。
- 图/表/公式：``scope = chapter`` 时每章重置；附录用 ``{label}.{n}``；子式用 ``a/b/c``。
- 不编号部件（摘要/目录/参考文献）内的 H1 不计数、不显示号。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import rules_builtin  # noqa: F401  注册内置规则（get() 依赖）
from ..config.profile import Profile
from ..diagnostics import Collector, Diagnostic, Location
from ..rules import get
from .model import (
    Document,
    Equation,
    Figure,
    FigureGroup,
    Heading,
    Table,
    XRef,
    iter_inlines_with_block,
    plain_text,
)

SUB_LETTERS = "abcdefghijklmnopqrstuvwxyz"


@dataclass
class Target:
    """可被引用的目标。"""

    id: str
    kind: str  # sec / fig / tab / eq
    number: str  # "3.2" / "图3.1" 的数字部分
    label: str  # 完整显示文本（题注前缀/标题前缀）
    part_id: str | None
    src: str
    line: int
    sub_numbers: dict[str, str] = field(default_factory=dict)  # 子图/子式 "a" -> "3.4a"


@dataclass
class NumberingResult:
    targets: dict[str, Target] = field(default_factory=dict)  # id -> Target
    refs: list[tuple[XRef, Target | None, str, int]] = field(
        default_factory=list
    )  # (xref, target, file, line)
    chapter_count: int = 0


class _Counters:
    def __init__(self) -> None:
        self.ch = 0
        self.sec = 0
        self.sub = 0
        self.subsub = 0
        self.fig = 0
        self.tab = 0
        self.eq = 0
        self.appendix_label: str | None = None  # 当前部件为附录时的 label

    def chapter_prefix(self) -> str:
        return self.appendix_label if self.appendix_label else str(self.ch)

    def reset_section(self) -> None:
        self.sec = self.sub = self.subsub = 0


def _fmt(pattern: str, **kw) -> str:
    """``{ch}.{n}`` 模板；缺键时保留原样以便诊断看到。"""
    try:
        return pattern.format(**kw)
    except (KeyError, IndexError):
        return pattern


def number_project(
    parts: list[tuple[object, Document]],  # (PartSpec, Document)
    profile: Profile,
    collector: Collector,
) -> NumberingResult:
    """为全部部件编号。``parts`` 已按清单顺序排列且已解析。"""
    result = NumberingResult()
    counters = _Counters()
    numbering = profile.data.get("numbering", {})
    heading_cfg = profile.data.get("heading", {})
    numbered_depth = int(heading_cfg.get("numbered_depth", 3))
    roles = profile.data.get("roles", {})

    def add_target(
        node_id: str | None, kind: str, number: str, label: str, part_id, src, line: int, subs=None
    ) -> None:
        if not node_id:
            return
        if node_id in result.targets:
            first = result.targets[node_id]
            collector.add(
                Diagnostic(
                    "STRUCT/DUP-ID",
                    get("STRUCT/DUP-ID").default,
                    f"ID {node_id!r} 重复：{first.src}:{first.line} 与 {src}:{line}",
                    expected="全项目 ID 唯一",
                    suggestion="改掉其中一个 ID，并同步更新所有 [@…] 引用",
                    location=Location(file=src, line=line),
                )
            )
            return
        result.targets[node_id] = Target(
            node_id, kind, number, label, part_id, src, line, subs or {}
        )

    for part, doc in parts:
        role_name = getattr(part, "role", None)
        role = roles.get(role_name, {})
        part_numbered = bool(role.get("numbered", True))
        part_id = getattr(part, "id", None)
        label = getattr(part, "label", None)
        counters.appendix_label = None
        if role_name == "appendix":
            counters.appendix_label = str(label) if label else None
            # 附录是独立编号域：图/表/式计数从 1 重开
            counters.fig = counters.tab = counters.eq = 0
            counters.reset_section()

        # 该部件内遇到的块：标题层级需相对 H1 计算
        for node in doc.blocks:
            if isinstance(node, Heading):
                level = node.level
                if level == 1:
                    if part_numbered:
                        if counters.appendix_label:
                            node.number = None
                            node.label = _fmt(
                                numbering.get("section", {}).get("appendix", "附录{label}"),
                                label=counters.appendix_label,
                            ) + heading_cfg.get(
                                "chapter_separator", heading_cfg.get("separator", " ")
                            )
                            counters.reset_section()
                        else:
                            counters.ch += 1
                            counters.reset_section()
                            counters.fig = counters.tab = counters.eq = 0
                            node.number = str(counters.ch)
                            node.label = _fmt(
                                role.get("label_pattern", "{n}"), n=counters.ch
                            ) + heading_cfg.get(
                                "chapter_separator", heading_cfg.get("separator", " ")
                            )
                    else:
                        node.number = None
                        node.label = None
                elif level == 2:
                    if not part_numbered:
                        node.number = node.label = None
                    else:
                        counters.sec += 1
                        counters.sub = counters.subsub = 0
                        key = "appendix_section" if counters.appendix_label else "section"
                        node.number = _fmt(
                            numbering.get("section", {}).get(key, "{ch}.{n}"),
                            ch=counters.chapter_prefix(),
                            label=counters.appendix_label,
                            n=counters.sec,
                        )
                        node.label = node.number + heading_cfg.get("separator", " ")
                elif level == 3:
                    if not part_numbered or level > numbered_depth:
                        node.number = node.label = None
                    else:
                        counters.sub += 1
                        counters.subsub = 0
                        key = "appendix_subsection" if counters.appendix_label else "subsection"
                        node.number = _fmt(
                            numbering.get("section", {}).get(key, "{ch}.{n}.{m}"),
                            ch=counters.chapter_prefix(),
                            label=counters.appendix_label,
                            n=counters.sec,
                            m=counters.sub,
                        )
                        node.label = node.number + heading_cfg.get("separator", " ")
                else:
                    node.number = node.label = None
                add_target(
                    node.id,
                    "app" if (level == 1 and counters.appendix_label) else "sec",
                    node.number or "",
                    # 附录 H1：label 用裸字母（"A"），供 xref.app 的 "附录{label}" 用
                    counters.appendix_label
                    if (level == 1 and counters.appendix_label)
                    # 行内片段里的文字也是标题文字：要递归展开（Span 没有自己的 text）
                    else (node.label or "") + plain_text(node.children).replace("\n", " "),
                    part_id,
                    doc.path,
                    node.src.line_start,
                )
            elif (isinstance(node, Figure) and not node.group) or isinstance(node, FigureGroup):
                counters.fig += 1
                fig_cfg = numbering.get("figures", {})
                key_label = "appendix_label" if counters.appendix_label else "label"
                key_num = "appendix_num" if counters.appendix_label else "num"
                lbl = _fmt(
                    fig_cfg.get(key_label, "图{ch}.{n}"),
                    ch=counters.chapter_prefix(),
                    label=counters.appendix_label,
                    n=counters.fig,
                )
                num = _fmt(
                    fig_cfg.get(key_num, "{ch}.{n}"),
                    ch=counters.chapter_prefix(),
                    label=counters.appendix_label,
                    n=counters.fig,
                )
                if isinstance(node, FigureGroup):
                    node.label, node.number = lbl, num
                    add_target(
                        node.id,
                        "fig",
                        num,
                        lbl,
                        part_id,
                        doc.path,
                        node.src.line_start,
                        {SUB_LETTERS[i]: num + SUB_LETTERS[i] for i in range(len(node.items))},
                    )
                else:
                    node.label, node.number = lbl, num
                    add_target(node.id, "fig", num, lbl, part_id, doc.path, node.src.line_start)
            elif isinstance(node, Table):
                counters.tab += 1
                tab_cfg = numbering.get("tables", {})
                key_label = "appendix_label" if counters.appendix_label else "label"
                key_num = "appendix_num" if counters.appendix_label else "num"
                lbl = _fmt(
                    tab_cfg.get(key_label, "表{ch}.{n}"),
                    ch=counters.chapter_prefix(),
                    label=counters.appendix_label,
                    n=counters.tab,
                )
                num = _fmt(
                    tab_cfg.get(key_num, "{ch}.{n}"),
                    ch=counters.chapter_prefix(),
                    label=counters.appendix_label,
                    n=counters.tab,
                )
                node.label, node.number = lbl, num
                add_target(
                    node.id,
                    "tab",
                    num,
                    lbl,
                    part_id,
                    doc.path,
                    (node.caption_src or node.src).line_start,
                )
            elif isinstance(node, Equation):
                counters.eq += 1
                eq_cfg = numbering.get("equations", {})
                key_label = "appendix_label" if counters.appendix_label else "label"
                key_num = "appendix_num" if counters.appendix_label else "num"
                num = _fmt(
                    eq_cfg.get(key_num, "{ch}.{n}"),
                    ch=counters.chapter_prefix(),
                    label=counters.appendix_label,
                    n=counters.eq,
                )
                if node.sub:
                    n_lines = (
                        len([ln for ln in node.latex.split("\n") if ln.strip()])
                        if "\n" in node.latex
                        else 2
                    )
                    nums = [num + SUB_LETTERS[i] for i in range(n_lines)]
                    lbls = [
                        _fmt(
                            eq_cfg.get("sub_label", "（{ch}.{n}{sub}）"),
                            ch=counters.chapter_prefix(),
                            label=counters.appendix_label,
                            n=counters.eq,
                            sub=SUB_LETTERS[i],
                        )
                        for i in range(n_lines)
                    ]
                    node.number, node.label = nums, lbls  # type: ignore[assignment]
                    add_target(
                        node.id,
                        "eq",
                        num,
                        lbls[0],
                        part_id,
                        doc.path,
                        node.src.line_start,
                        {SUB_LETTERS[i]: nums[i] for i in range(n_lines)},
                    )
                else:
                    lbl = _fmt(
                        eq_cfg.get(key_label, "（{ch}.{n}）"),
                        ch=counters.chapter_prefix(),
                        label=counters.appendix_label,
                        n=counters.eq,
                    )
                    node.number, node.label = num, lbl
                    add_target(node.id, "eq", num, lbl, part_id, doc.path, node.src.line_start)

    result.chapter_count = counters.ch

    # 第二遍：解析交叉引用
    xref_cfg = profile.data.get("xref", {})
    for _part, doc in parts:
        for inl, src in iter_inlines_with_block(doc.blocks):
            if not isinstance(inl, XRef):
                continue
            line = getattr(src, "line_start", None)
            if inl.kind not in xref_cfg:
                collector.add(
                    Diagnostic(
                        "XREF/UNKNOWN-KIND",
                        get("XREF/UNKNOWN-KIND").default,
                        f"未知引用类型 {inl.kind!r}：{inl.raw}",
                        expected="类型前缀 ∈ profile [xref]：" + " / ".join(xref_cfg),
                        location=Location(file=doc.path, line=line),
                    )
                )
                continue
            target = result.targets.get(f"{inl.kind}:{inl.target}")
            result.refs.append((inl, target, doc.path, line or 0))
            if target is None:
                collector.add(
                    Diagnostic(
                        "XREF/UNRESOLVED",
                        get("XREF/UNRESOLVED").default,
                        f"引用 {inl.raw} 指向不存在的 ID",
                        expected=f"存在 {{{inl.kind}:{inl.target}}}",
                        suggestion="检查拼写；或在目标处补 ID",
                        location=Location(file=doc.path, line=line),
                    )
                )
            elif inl.sub and inl.sub not in target.sub_numbers:
                collector.add(
                    Diagnostic(
                        "XREF/UNRESOLVED",
                        get("XREF/UNRESOLVED").default,
                        f"引用 {inl.raw} 指向 {inl.kind}:{inl.target} 的子项 {inl.sub!r}，但目标只有 {sorted(target.sub_numbers) or '无子项'}",
                        location=Location(file=doc.path, line=line),
                    )
                )
    return result


def xref_text(target: Target, sub: str | None, xref_cfg: dict) -> str:
    """按 profile ``[xref].<kind>.pattern`` 生成引用文字（如"图3.1""式（3.4a）""3.2节""附录A"）。

    可用占位：``{num}`` = 纯编号（子项时为 "3.4a"）；``{label}`` = 完整显示标签
    （图/表 = "图3.1"；公式 = "（3.1）"；节 = "3.2"；附录 = "A"）。
    """
    pat = xref_cfg.get(target.kind, {}).get("pattern", "{num}")
    num = target.sub_numbers.get(sub, target.number) if sub else target.number
    if target.kind == "eq":
        label = f"（{num}）"
    elif target.kind == "app":
        label = target.label  # 裸字母
    elif sub:
        # 子图/子式：按主标签的形态替换编号部分
        label = target.label.replace(target.number, num) if target.number in target.label else num
    else:
        label = target.label
    try:
        return pat.format(num=num, label=label)
    except (KeyError, IndexError):
        return pat
