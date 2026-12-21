"""中立文档模型：解析器的输出、渲染器与检查器的共同输入（ADR 002）。

设计原则：
- 每个节点带 ``src``（文件、起止行），诊断与锚点都靠它。
- 只表达**语义**（段落、标题、图、表、公式、引用…），不含任何版式决定。
- ID 与显示号分离：节点只有 ``id``；显示号由 numbering 模块计算后填入 ``label``。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Src:
    file: str
    line_start: int  # 1-based，含
    line_end: int  # 1-based，不含

    def __str__(self) -> str:
        return (
            f"{self.file}:{self.line_start}"
            if self.line_start == self.line_end - 1
            else f"{self.file}:{self.line_start}-{self.line_end - 1}"
        )


@dataclass
class Attrs:
    """一个属性组（ADR 009 §2）的切分结果，由 ``md.attrs.split_attrs`` 产出。

    只有整组内容都能完整切成合法的项时才会有这个对象；切不净的花括号组不算属性，留在正文里。
    这里只记录"写了什么"——键是否适用于该位置、取值是否合法、变体是否声明，由 ``md.attrs.validate_attrs`` 判断。

    - ``id``：``#id`` 去掉井号；
    - ``variants``：``.名字`` 去掉点，按书写顺序；
    - ``flags``：裸键（= True）与 ``键=true/false``；同一键写多次，后写的生效；
    - ``values``：``键=值``（非布尔的值；双引号串去掉引号）。
    """

    id: str | None = None
    variants: list[str] = field(default_factory=list)
    flags: dict[str, bool] = field(default_factory=dict)
    values: dict[str, str] = field(default_factory=dict)
    raw: str = ""  # 组内原文（不含花括号）
    src: Src | None = None  # 组所在的源位置；行内片段拿不到精确行时是所属块的位置

    def has(self, key: str) -> bool:
        return key in self.flags or key in self.values

    def get(self, key: str) -> bool | str | None:
        """键的值：``键=值`` 给字符串，裸键 / ``键=true|false`` 给布尔，没写给 None。"""
        if key in self.values:
            return self.values[key]
        return self.flags.get(key)


# ---------- 行内 ----------


@dataclass
class Inl:
    """行内节点基类。"""


@dataclass
class Text(Inl):
    text: str


@dataclass
class Emph(Inl):
    kind: str  # "strong" | "em"
    children: list[Inl]


@dataclass
class Span(Inl):
    """行内片段 ``[文字]{…}``（ADR 009，可嵌套）。``attrs`` 是切分结果；是否合法由 lint / build 判断。"""

    attrs: Attrs
    children: list[Inl]


@dataclass
class Code(Inl):
    text: str


@dataclass
class Math(Inl):
    latex: str


@dataclass
class XRef(Inl):
    kind: str  # fig/tab/eq/sec
    target: str
    sub: str | None = None
    raw: str = ""


@dataclass
class Cite(Inl):
    keys: list[str]
    raw: str = ""


@dataclass
class Link(Inl):
    href: str
    children: list[Inl]


@dataclass
class SoftBreak(Inl):
    pass


@dataclass
class LineBreak(Inl):
    """表单元格内 <br>。"""


@dataclass
class Raw(Inl):
    """被拒绝但保留的原始内容（html_inline 等），供诊断定位；渲染器不会输出它。"""

    raw: str
    kind: str


# ---------- 单元格 ----------


@dataclass
class Cell:
    """表格单元格：开头的属性组 ``{colspan=2 valign=top} 文字``（ADR 009 / 010）与行内内容。"""

    attrs: Attrs | None = None
    children: list[Inl] = field(default_factory=list)


# ---------- 块 ----------


@dataclass
class Block:
    src: Src


@dataclass
class Heading(Block):
    level: int  # 1..4
    id: str | None
    children: list[Inl]
    # 编号后填充
    number: str | None = None  # "3.2"
    label: str | None = None  # "3.2  " 含分隔符的显示前缀
    attrs: Attrs | None = None  # 行末属性组；id 由 attrs.id 同步（保留 id 字段：既有消费方都读它）


@dataclass
class Para(Block):
    children: list[Inl]
    attrs: Attrs | None = None  # 段末同一行，或紧随段落之后独占一行的属性组


@dataclass
class Figure(Block):
    id: str | None
    caption: list[Inl]  # alt 文本
    src_path: str  # 原始路径（相对 md）
    width: str | None = None  # "120mm" | "80%"
    height: str | None = None
    # 编号后填充
    number: str | None = None
    label: str | None = None  # "图3.1"
    group: FigureGroup | None = None
    align: str | None = None  # "left" | "center" | "right"
    attrs: Attrs | None = None  # 图片后紧跟的那一组；width / height / align 取自其中的值


@dataclass
class FigureGroup(Block):
    """连续图片 + 总题。子图各自是 Figure，group 指回此处。"""

    id: str | None
    caption: list[Inl]
    items: list[Figure] = field(default_factory=list)
    number: str | None = None
    label: str | None = None
    caption_attrs: Attrs | None = None  # 总题行末的属性组（只有 #fig:id 合法）


@dataclass
class Table(Block):
    id: str | None
    caption: list[Inl] | None  # 来自下一行 ": 题注"
    caption_src: Src | None
    header: list[list[Cell]]
    aligns: list[str | None]  # "left"/"center"/"right"/None
    rows: list[list[Cell]]
    number: str | None = None
    label: str | None = None
    raw_rows: list[str] | None = None  # 源文件里的行（供 lint 数列数：解析器会静默截断/补齐单元格）
    caption_attrs: Attrs | None = None  # 表题行末的属性组（只有 #tab:id 合法）


@dataclass
class Equation(Block):
    """独立公式；sub=True 时每行一个子式。"""

    id: str | None
    latex: str
    sub: bool = False
    number: str | None = None  # "3.1" 或 ["3.4a", "3.4b"]
    label: str | None = None  # "（3.1）" 或 ["（3.4a）", ...]
    attrs: Attrs | None = None  # 结尾 $$ 同行的属性组；id / sub 取自它


@dataclass
class ListBlock(Block):
    ordered: bool
    items: list[list[Block]]  # 每项一组块（通常一个 Para）
    start: int = 1


@dataclass
class Quote(Block):
    items: list[Block]


@dataclass
class CodeBlock(Block):
    text: str
    lang: str = ""


@dataclass
class Comment(Block):
    text: str


@dataclass
class PageBreak(Block):
    pass


@dataclass
class RawBlock(Block):
    """被拒绝的块（html_block 等），保留原文供诊断。"""

    raw: str
    kind: str


@dataclass
class Document:
    """一个 Markdown 文件解析结果。"""

    path: str
    blocks: list[Block] = field(default_factory=list)
    # 词法发现（不属于 AST）：rule_id -> [(line, col, snippet)]
    lex: list[tuple[str, int, int, str]] = field(default_factory=list)
    # 文件级事实
    newline: str = "lf"  # "lf" | "crlf" | "mixed"
    bom: bool = False
    lines: list[str] = field(
        default_factory=list
    )  # 归一化后的源行（LF），供行级规则（HARD-WRAP 等）取上下文


def walk_blocks(doc: Document):
    yield from doc.blocks


def iter_blocks(blocks):
    """全部块，含列表项 / 引用块里的嵌套块（深度优先）。"""
    for b in blocks:
        yield b
        if isinstance(b, ListBlock | Quote):
            for item in b.items:
                yield from iter_blocks(item if isinstance(item, list) else [item])


def iter_spans(nodes) -> list[Span]:
    """行内节点里的全部片段（含嵌套的）。"""
    out: list[Span] = []

    def go(ns):
        for n in ns:
            if isinstance(n, Span):
                out.append(n)
                go(n.children)
            elif isinstance(n, Emph | Link):
                go(n.children)

    go(nodes)
    return out


def iter_inlines_with_block(blocks) -> list[tuple[Inl, Src | None]]:
    """同 iter_inlines，但每个行内节点带上它所属**最外层块**的 Src。

    诊断要报 file:line（任务书："错误有位置"）；iter_inlines 拍平后丢了块，XREF/UNRESOLVED 这类
    交叉引用诊断曾经因此没有行号，refs 记录的行号也一直是占位 0。
    嵌套块（列表项、引用里的段落）用最外层块的 src：对用户而言"这一条列表项的第 N 行"比内部段落的偏移更好找。
    """
    out: list[tuple[Inl, Src | None]] = []

    def go(nodes, src):
        for n in nodes:
            if isinstance(n, Text | Code | Math | XRef | Cite | Raw | LineBreak | SoftBreak):
                out.append((n, src))
            elif isinstance(n, Emph | Link | Span):
                go(n.children, src)

    def blk(bs, outer_src=None):
        for b in bs:
            src = outer_src if outer_src is not None else getattr(b, "src", None)
            if isinstance(b, Heading | Para):
                go(b.children, src)
            elif isinstance(b, (Figure, FigureGroup)):
                go(b.caption, src)
            elif isinstance(b, Table):
                # header 是"行的列表"（可以有多行表头）：要和 rows 一起摊开成行
                for row in [*b.header, *b.rows]:
                    for cell in row:
                        go(cell.children, src)
                if b.caption:
                    go(b.caption, src)
            elif isinstance(b, ListBlock | Quote):
                for item in b.items:
                    blk(item if isinstance(item, list) else [item], src)

    blk(blocks)
    return out


def iter_inlines(blocks) -> list[Inl]:
    out: list[Inl] = []

    def go(nodes):
        for n in nodes:
            if isinstance(n, Text | Code | Math | XRef | Cite | Raw | LineBreak | SoftBreak):
                out.append(n)
            elif isinstance(n, Emph | Link | Span):
                go(n.children)

    def blk(bs):
        for b in bs:
            if isinstance(b, Heading | Para):
                go(b.children)
            elif isinstance(b, (Figure, FigureGroup)):
                go(b.caption)
            elif isinstance(b, Table):
                for row in [*b.header, *b.rows]:  # header 是行的列表，与 rows 一起摊开
                    for cell in row:
                        go(cell.children)
                if b.caption:
                    go(b.caption)
            elif isinstance(b, ListBlock | Quote):
                for item in b.items:
                    blk(item if isinstance(item, list) else [item])

    blk(blocks)
    return out


def plain_text(nodes) -> str:
    """行内节点的纯文本（递归展开 Emph/Link/Span；XRef/Cite 取其占位文本，LineBreak/SoftBreak 取空格）。

    注意不能只 join ``n.text``：Emph 没有 text 属性，``**关键词**：…`` 会被漏掉"关键词"。
    """
    parts: list[str] = []

    def go(ns):
        for n in ns:
            if isinstance(n, Text | Code | Math):
                parts.append(n.text if not isinstance(n, Math) else n.latex)
            elif isinstance(n, Emph | Link | Span):
                go(n.children)
            elif isinstance(n, XRef | Cite):
                parts.append(getattr(n, "text", "") or "")
            elif isinstance(n, LineBreak | SoftBreak):
                parts.append(" ")
            elif isinstance(n, Raw):
                parts.append(n.raw)

    go(nodes)
    return "".join(parts)
