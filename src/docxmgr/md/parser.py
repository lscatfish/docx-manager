"""受限 Markdown 解析：markdown-it-py AST → 中立文档模型（ADR 002，规格见 docs/markdown-spec.md）。

解析器配置：
- CommonMark + table；**关闭** lheading / hr / code（缩进代码块）；
- **开启** html 仅为了拿到 html_block / html_inline token 以便**拒绝**它们（注释与表内 <br> 除外）；
- dollarmath 行内公式；独立公式由自定义规则拦截以支持结尾 ``{#eq:id sub}``；
- 自定义块规则：dm_math_block、dm_caption（表/图组后的 ``: 题注``）、dm_pagebreak；
- 行内片段 ``[文字]{…}``（ADR 009）是自定义行内规则 dm_span，排在 link 之前。

后处理（core 层之后，在 token 流上）：标题行末属性组、图片后紧跟的属性组、段末属性组、单元格开头属性组、
图组识别。属性组一律用 md.attrs.split_attrs **严格切分**——切不净的花括号组不是属性，原样留在正文里
（词法层报 MD/ATTR-SUSPECT）。
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token
from mdit_py_plugins.dollarmath import dollarmath_plugin

from .attrs import looks_like_attr, split_attrs
from .model import (
    Attrs,
    Block,
    Cell,
    Cite,
    Code,
    CodeBlock,
    Comment,
    Document,
    Emph,
    Equation,
    Figure,
    FigureGroup,
    Heading,
    Inl,
    LineBreak,
    Link,
    ListBlock,
    Math,
    PageBreak,
    Para,
    Quote,
    Raw,
    RawBlock,
    SoftBreak,
    Span,
    Src,
    Table,
    Text,
    XRef,
    iter_blocks,
    plain_text,
)

ATTR_BODY = r"[^{}\n]*"
TRAILING_ATTR_RE = re.compile(rf"(?<!\{{)\{{({ATTR_BODY})\}}[ \t]*$")  # 一段文字的末尾
ALONE_ATTR_RE = re.compile(rf"^\s*\{{({ATTR_BODY})\}}\s*$")  # 整段文字就是一个组
LEADING_ATTR_RE = re.compile(rf"^\s*(?<!\{{)\{{({ATTR_BODY})\}}(?!\}})")  # 一段文字的开头
GROUP_RE = re.compile(rf"(?<!\{{)\{{({ATTR_BODY})\}}")  # 行里的每个花括号组（不嵌套）
# 词法扫描"像属性"的组之前先掩掉的内容：行内代码与行内公式里的花括号是内容，不是写错的属性
MASKED_INLINE_RE = re.compile(r"`[^`\n]*`|(?<!\\)\$(?!\$)[^$\n]+?\$")
CITE_RE = re.compile(
    r"\[@((?:[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)?(?:@[A-Za-z0-9]+)?)(?:\s*;\s*@[A-Za-z0-9_-]+)*)\]"
)
XREF_ONE = re.compile(r"^([a-z]+):([A-Za-z0-9_-]+)(?:@([A-Za-z0-9]+))?$")
ID_SLUG = re.compile(r"^[A-Za-z0-9_-]+$")
PAGEBREAK = "\\pagebreak"
KNOWN_XREF_KINDS = (
    "fig",
    "tab",
    "eq",
    "sec",
)  # 默认（仅供文档/测试参考）；权威来源是 profile [xref]

# 词法规则（只查局部；详见 markdown-spec §12）
LEX: list[tuple[str, re.Pattern[str]]] = [
    ("MD/LEGACY-EMBED", re.compile(r"^!\[\[[^\]]+\]\]\s*$")),
    ("MD/UNSUPPORTED-REF-IMAGE", re.compile(r"^!\[[^\]]*\]\[[^\]]+\]")),
    ("MD/UNSUPPORTED-REF-DEF", re.compile(r"^\[(?!\^)[^\]]+\]:\s+\S+")),  # 脚注定义 [^1]: 另有规则
    ("MD/UNSUPPORTED-HR", re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")),
    ("MD/INDENTED-BLOCK", re.compile(r"^ {4,}\S")),
    ("MD/UNSUPPORTED-STRIKE", re.compile(r"~~")),
    ("MD/UNSUPPORTED-FOOTNOTE", re.compile(r"\[\^[^\]]+\]")),
    ("MD/UNSUPPORTED-ENTITY", re.compile(r"&[a-zA-Z]+;|&#\d+;")),
    ("MD/UNSUPPORTED-HARD-BREAK", re.compile(r"[ ]{2,}$|\\$")),
    # 独占一行的 {…}：只有紧跟在段落之后、且切得净的才算段落属性（_pop_para_attrs 消费掉以后，
    # parse_markdown 会把那一行的这条词法记录拿掉）；别处出现仍是未知扩展
    ("MD/UNKNOWN-EXTENSION", re.compile(r"^\s*(:::|%%|\{[^}]*\}\s*$)")),
    # MATH/TAG-NOT-ALLOWED 不在通用扫描里：\tag 只在 $$ 块内才算"手写公式编号"（_lex_scan 的 tag_hit），
    # 行内 $…$ 里是非法 LaTeX、代码块里是文本；这样 lint 报的位置与 --fix 能修的位置完全一致（H8）
    ("TEXT/TRAILING-SPACE", re.compile(r"[ \t]+$")),
    ("MD/TAB", re.compile(r"\t")),
]


def make_parser() -> MarkdownIt:
    md = MarkdownIt("commonmark").enable("table").disable(["lheading", "hr", "code"])
    md.options["html"] = True  # 仅为捕获 html token 以便拒绝；模型层只放行注释与 <br>
    md.use(dollarmath_plugin, allow_space=False, allow_digits=False)
    md.inline.ruler.before("link", "dm_span", _span_rule)
    md.block.ruler.before("fence", "dm_pagebreak", _pagebreak_rule, {"alt": ["paragraph"]})
    md.block.ruler.before(
        "table",
        "dm_math_block",
        _math_block_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.block.ruler.after("table", "dm_caption", _caption_rule)
    return md


# ---------------- 自定义行内规则 ----------------


def _span_rule(state: StateInline, silent: bool) -> bool:
    """行内片段 ``[文字]{…}``（ADR 009）：``]`` 后紧跟一个**合法**属性组才是片段，可嵌套。

    其余情形一律不匹配，让给后面的规则或文字：
    - ``[文字](url)``：``]`` 后是 ``(``，由 link 规则处理（本规则排在 link 之前，先问到它）；
    - ``[@fig:x]``、``[@k1; @k2]``：没有紧跟的 ``{``，仍是 text 里的引用；
    - ``[文字]{切不净}``：原样留在正文里，由词法报 MD/ATTR-SUSPECT。

    片段内容在**自己的**行内状态里解析（与 image 解析 alt 的方式相同），产出带 children 的单个 token：
    这样内容的边界就是方括号。dollarmath 的行内规则找闭合 ``$`` 时不看 posMax，若在同一状态里
    续着解析，``[$a]{.hei} 与 $b$`` 会把后面的 ``$b$`` 一起吞进去。
    """
    src = state.src
    start = state.pos
    if src[start] != "[":
        return False
    # disableNested=False：片段里可以再套片段（内层的 "[" 是 token 的开头，不算多一层方括号）
    label_end = state.md.helpers.parseLinkLabel(state, start, False)
    if label_end <= start + 1:  # 没有闭括号，或空片段 []
        return False
    pos = label_end + 1
    if pos >= state.posMax or src[pos] != "{":
        return False
    close = src.find("}", pos + 1)
    if close < 0:
        return False
    body = src[pos + 1 : close]
    if "\n" in body or "{" in body:
        return False
    attrs = split_attrs(body)
    if attrs is None:
        return False
    if silent:
        state.pos = close + 1
        return True
    children: list[Token] = []
    state.md.inline.parse(src[start + 1 : label_end], state.md, state.env, children)
    token = state.push("dm_span", "span", 0)
    token.content = src[start + 1 : label_end]
    token.children = children or None
    token.meta["attrs"] = attrs
    state.pos = close + 1
    return True


# ---------------- 自定义块规则 ----------------


def _line(state: StateBlock, ln: int) -> str:
    return state.getLines(ln, ln + 1, state.sCount[ln], False).rstrip("\n")


def _pagebreak_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    if _line(state, startLine).strip() != PAGEBREAK:
        return False
    if silent:
        return True
    tok = state.push("dm_pagebreak", "", 0)
    tok.map = [startLine, startLine + 1]
    state.line = startLine + 1
    return True


def _math_block_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    """``$$`` 开头的独立公式：结尾 ``$$`` 同行可跟 ``{#eq:id sub}``。dollarmath 不支持尾随属性，故在其之前拦截。"""
    first = _line(state, startLine).strip()
    if not first.startswith("$$"):
        return False
    if silent:
        return True
    rest = first[2:]
    # 单行形式 $$ latex $$ {attrs}
    m = re.match(rf"^(.*?)\$\$(\s*\{{({ATTR_BODY})\}})?\s*$", rest)
    if m and m.group(1).strip():
        latex, attrs = m.group(1).strip(), m.group(3) or ""
        end = startLine + 1
    else:
        latex_lines = [rest.strip()] if rest.strip() else []
        ln = startLine + 1
        attrs = ""
        closed = False
        while ln < endLine:
            text = _line(state, ln)
            m = re.match(rf"^(.*?)\$\$(\s*\{{({ATTR_BODY})\}})?\s*$", text)
            if m:
                if m.group(1).strip():
                    latex_lines.append(m.group(1).rstrip())
                attrs = m.group(3) or ""
                closed = True
                break
            latex_lines.append(text)
            ln += 1
        if not closed:
            return False
        latex = "\n".join(latex_lines).strip()
        end = ln + 1
    if not latex:
        return False
    tok = state.push("dm_math_block", "", 0)
    tok.content = latex
    tok.markup = "$$"
    tok.meta["attrs"] = attrs
    tok.map = [startLine, end]
    state.line = end
    return True


def _caption_rule(state: StateBlock, startLine: int, endLine: int, silent: bool) -> bool:
    """紧跟表格（**无空行**）的 ``: 题注 {#id}``。紧贴时会被表格规则吞成正文行，由 _table() 剥出；
    这里兜住 markdown-it 在 table_close 后、空行被跳过时仍能进来的情况——必须要求题注行就是表格的下一行，
    否则"表格 + 空行 + : 题注"会被错误附着（规格要求 CAPTION-DETACHED 报错）。"""
    prev = state.tokens[-1] if state.tokens else None
    if prev is None or prev.type != "table_close" or prev.map is None:
        return False
    if startLine != prev.map[1]:
        return False
    text = _line(state, startLine).strip()
    if not text.startswith(":"):
        return False
    if silent:
        return True
    tok = state.push("dm_caption", "", 0)
    tok.content = text[1:].strip()
    tok.meta["for"] = "table"
    tok.map = [startLine, startLine + 1]
    state.line = startLine + 1
    return True


# ---------------- 入口 ----------------


def parse_markdown(text: str, *, file: str) -> Document:
    md = make_parser()
    doc = Document(path=file)
    doc.bom = text.startswith("\ufeff")
    if doc.bom:
        text = text[1:]
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    doc.newline = "crlf" if crlf and not lf else "mixed" if crlf and lf else "lf"
    lines = text.replace("\r\n", "\n").split("\n")
    doc.lines = lines
    _lex_scan(lines, doc)

    env: dict = {}
    tokens = md.parse(text.replace("\r\n", "\n"), env)
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            _split_heading_attrs(tokens[i + 1], t, file)
        elif t.type == "inline" and t.children:
            _attach_trailing_attrs(t)
        elif t.type == "dm_math_block":
            _note_bad_math_attrs(t, doc)
    doc.blocks = _convert(tokens, file, md, env)
    # 词法收窄：被当作段落属性消费掉的独占一行 {…} 不再是未知扩展（ADR 009 §3.4 的第二个位置）
    consumed = {
        p.attrs.src.line_start
        for p in iter_blocks(doc.blocks)
        if isinstance(p, Para) and p.attrs is not None and p.attrs.src is not None
    }
    if consumed:
        doc.lex = [e for e in doc.lex if not (e[0] == "MD/UNKNOWN-EXTENSION" and e[1] in consumed)]
    # 表格源行：markdown-it 会静默截断/补齐单元格，lint 需要原始行来数列数
    for b in doc.blocks:
        if isinstance(b, Table) and b.raw_rows is None:
            b.raw_rows = lines[b.src.line_start - 1 : b.src.line_end - 1]
    return doc


# ---------------- 属性组：在 token 流上摘取 ----------------


def _trailing_attrs(text: str) -> tuple[Attrs | None, str]:
    """一段文字末尾的合法属性组 → (属性组, 去掉它之后剩下的文字)；没有就 (None, 原文)。"""
    m = TRAILING_ATTR_RE.search(text)
    if not m:
        return None, text
    attrs = split_attrs(m.group(1))
    if attrs is None:
        return None, text
    return attrs, text[: m.start()].rstrip()


def _attach_trailing_attrs(inline: Token) -> None:
    """``![alt](src){#id width=..}``：markdown-it 把 ``{…}`` 留作 text 子 token，这里并入前一个 image token。

    图片**只吃紧跟其后的那一组**，而且必须是合法属性组：切不净的留在文字里，于是这一段不再是纯图片段落，
    报 MD/INLINE-IMAGE 而不是静默丢弃。再往后多出来的组属于段落，由 _pop_para_attrs 处理。
    """
    children = inline.children
    drop: set[int] = set()
    for k in range(len(children) - 1):
        t = children[k]
        nxt = children[k + 1]
        if t.type != "image" or t.meta.get("attrs") is not None or nxt.type != "text":
            continue
        m = LEADING_ATTR_RE.match(nxt.content)
        if not m:
            continue
        attrs = split_attrs(m.group(1))
        if attrs is None:
            continue
        t.meta["attrs"] = attrs
        _sync_image_attrs(t, attrs)
        nxt.content = nxt.content[m.end() :]
        if not nxt.content.strip():
            drop.add(k + 1)
    if drop:
        inline.children = [c for j, c in enumerate(children) if j not in drop]


def _sync_image_attrs(img: Token, attrs: Attrs) -> None:
    """图片 token 上保留 id / width / height（既有代码按这些键读）；取值只认 ``键=值``，裸键 ``width`` 不算。"""
    if attrs.id is not None:
        img.attrs["id"] = attrs.id
    for key in ("width", "height", "align"):
        value = attrs.values.get(key)
        if value is not None:
            img.attrs[key] = value


def _split_heading_attrs(inline: Token, heading_open: Token, file: str) -> None:
    """标题行末的完整属性组 ``## 标题 {#sec:h2 .note numbered=false}``。

    只认合法组；切不净的留在标题文字里（词法报 MD/ATTR-SUSPECT）。以前只认 ``{#id}``，
    多写了一项就"ID 不识别还不报"。"""
    children = inline.children
    if not children or children[-1].type != "text":
        return
    last = children[-1]
    attrs, rest = _trailing_attrs(last.content)
    if attrs is None:
        return
    if rest:
        last.content = rest
    else:
        children.pop()
    mp = heading_open.map or [0, 1]
    attrs.src = Src(file, mp[0] + 1, mp[1] + 1)
    heading_open.meta["attrs"] = attrs
    heading_open.meta["id"] = attrs.id


def _note_bad_math_attrs(t: Token, doc: Document) -> None:
    """``$$ … $$ {切不净}``：独立公式规则已经把花括号组从公式后面拿走了，而词法扫描又跳过公式块，
    这里补记一条 MD/ATTR-SUSPECT——否则这个组被吞得无声无息。"""
    body = t.meta.get("attrs") or ""
    if body and split_attrs(body) is None:
        end = (t.map or [0, 1])[1]
        doc.lex.append(("MD/ATTR-SUSPECT", end, 1, "{" + body + "}"))


def _pop_para_attrs(inline: Token) -> Attrs | None:
    """段落属性（ADR 009 §3.4）——两个位置，都在最后一个 text 子 token 上：

    1. 紧随段落之后、独占一行的 ``{…}``：CommonMark 把它当作段落的惰性延续，前一个 token 是软换行；
    2. 段落最后一行的行末。

    行内片段 / 图片自己的那一组已经被行内规则吃掉，这里看到的多出来的一组才属于段落。
    整段只有一个花括号组的不算段落属性（独占一行的 ``{…}`` 由词法报 MD/UNKNOWN-EXTENSION）。
    """
    children = inline.children
    if not children or children[-1].type != "text":
        return None
    first = children[0]
    if first.type == "text" and first.content.lstrip().startswith(":"):
        # 孤立的 ": 题注 {#tab:id}" 行是写错位置的表题，不是"段落 + 属性"：
        # 交给 STRUCT/CAPTION-DETACHED 去报，别把 {#tab:id} 当成段落的属性组摘走
        return None
    last = children[-1]
    m = ALONE_ATTR_RE.fullmatch(last.content)
    if m and len(children) >= 2 and children[-2].type == "softbreak":
        attrs = split_attrs(m.group(1))
        if attrs is not None:
            del children[-2:]  # 组，连同它前面的软换行
            return attrs
    attrs, rest = _trailing_attrs(last.content)
    if attrs is None:
        return None
    if rest:
        last.content = rest
    elif len(children) == 1:
        return None
    else:
        children.pop()
    return attrs


def _para(open_tok: Token, inline: Token, file: str) -> Para:
    """段落：先摘掉段末属性（两个位置），再把剩下的子 token 转成行内节点。"""
    src = _src(open_tok, file)
    attrs = _pop_para_attrs(inline)
    if attrs is not None:
        # 组在段落的最后一行（独占一行时也是最后一行）
        attrs.src = Src(file, src.line_end - 1, src.line_end)
    return Para(src=src, children=_inlines(inline.children or [], src=src), attrs=attrs)


# ---------------- 词法扫描 ----------------


def _suspect_groups(line: str) -> list[tuple[int, str]]:
    """ "像属性但不是合法属性组"的花括号组（ADR 009 §3.5）→ [(列下标, 片段)]。

    三处会提示：紧跟在 ``]`` 之后的（片段写法的特征）；行末且带特征的（含 ``=`` / ``:`` 或以 ``.`` 开头）；
    单元格开头且带特征的（``| {colspan:2} …``）。特征只在"切不净"时才算——合法的属性组不在这里报，
    它要么被某个位置消费掉、由位置校验报 MD/ATTR-*，要么是写错了位置的合法组，由对应的结构规则报。
    整行就是一个花括号组的不提示：那是 MD/UNKNOWN-EXTENSION（error），一件事只报一条。
    行内代码与行内公式先掩掉：``a[i]{j}``、``$x_{i}$`` 是内容，不是写错的属性。
    """
    masked = MASKED_INLINE_RE.sub(lambda m: " " * len(m.group(0)), line)
    out: list[tuple[int, str]] = []
    for m in GROUP_RE.finditer(masked):
        body = m.group(1)
        if split_attrs(body) is not None:
            continue
        before = masked[: m.start()]
        after_bracket = before.endswith("]")
        if not looks_like_attr(body):
            if after_bracket:
                out.append((m.start(), line[m.start() : m.end()]))
            continue
        whole_line = not before.strip() and not masked[m.end() :].strip()
        at_line_end = not masked[m.end() :].strip()
        at_cell_start = before.rstrip().endswith("|")
        if not whole_line and (at_line_end or after_bracket or at_cell_start):
            out.append((m.start(), line[m.start() : m.end()]))
    return out


def _lex_scan(lines: list[str], doc: Document) -> None:
    """逐行词法扫描（跳过围栏代码块、注释内部；公式块内只查 \\tag）。"""
    in_fence = False
    fence_marker = ""
    in_math = False
    in_comment = False

    def tag_hit(idx: int, s: str) -> None:
        if "\\tag{" in s:
            doc.lex.append(("MATH/TAG-NOT-ALLOWED", idx, s.index("\\tag{") + 1, s.strip()[:60]))

    for idx, s in enumerate(lines, 1):
        stripped = s.strip()
        if "<!--" in stripped and not in_comment:
            if "-->" in stripped and stripped.index("-->") > stripped.index("<!--"):
                continue  # 单行注释整体跳过
            in_comment = True
            continue
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if in_fence:
            if stripped.startswith(fence_marker):
                in_fence = False
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence, fence_marker = True, stripped[:3]
            continue
        if in_math:
            tag_hit(idx, s)
            if "$$" in stripped:
                in_math = False
            continue
        if stripped.startswith("$$"):
            tag_hit(idx, s)
            if stripped.count("$$") < 2 or stripped == "$$":
                in_math = True
            continue
        for rid, pat in LEX:
            m = pat.search(s)
            if m:
                doc.lex.append((rid, idx, m.start() + 1, stripped[:60]))
        for col, snippet in _suspect_groups(s):
            doc.lex.append(("MD/ATTR-SUSPECT", idx, col + 1, snippet[:60]))


# ---------------- token → 模型 ----------------


def _src(t: Token, file: str) -> Src:
    mp = t.map or [0, 0]
    return Src(file, mp[0] + 1, mp[1] + 1)


def _images_in_para(tokens: list[Token], i: int) -> list[Token] | None:
    """段落仅由图片与软换行组成（N ≥ 1）→ 返回图片 token 列表；否则 None。

    注意：Markdown 的"惰性段落延续"会把紧跟图片的 ``: 题注`` 行并入同一段落，所以这里
    先按行拆 inline 内容，把末尾的 ``: …`` 行视为题注（由调用方处理）。"""
    if not (
        tokens[i].type == "paragraph_open"
        and i + 2 < len(tokens)
        and tokens[i + 2].type == "paragraph_close"
    ):
        return None
    inline = tokens[i + 1]
    children = inline.children or []
    if not children or any(c.type not in ("image", "softbreak") for c in children):
        return None
    imgs = [c for c in children if c.type == "image"]
    return imgs if imgs else None


def _split_trailing_caption_line(inline: Token) -> str | None:
    """若 inline 内容最后一行以 ``:`` 开头，剥离该行并返回题注文本（修改 inline.content 与 children 不变；
    由调用方在 _inlines 之前调用并把图片 tokens 重新解析）。"""
    lines = inline.content.rstrip("\n").split("\n")
    if len(lines) < 2:
        return None
    last = lines[-1].strip()
    if not last.startswith(":"):
        return None
    return last[1:].strip()


def _convert(tokens: list[Token], file: str, md: MarkdownIt, env: dict) -> list[Block]:
    out: list[Block] = []
    i = 0
    n = len(tokens)
    while i < n:
        t = tokens[i]
        if t.type == "heading_open":
            src = _src(t, file)
            out.append(
                Heading(
                    src=src,
                    level=int(t.tag[1:]),
                    id=t.meta.get("id"),
                    children=_inlines(tokens[i + 1].children or [], src=src),
                    attrs=t.meta.get("attrs"),
                )
            )
            i += 3
        elif t.type == "paragraph_open":
            # 图片段落：内容按行拆，每行一张图；末尾 ": 题注" 行为图组总题
            inline = tokens[i + 1]
            lines = inline.content.rstrip("\n").split("\n")
            caption_text: str | None = None
            if len(lines) >= 2 and lines[-1].strip().startswith(":"):
                # 仅当前面的每一行都是单独的图片时才认定为图组
                if all(_re_parse_image_line(ln, md) for ln in lines[:-1]):
                    caption_text = lines[-1].strip()[1:].strip()
                    image_lines = lines[:-1]
                else:
                    image_lines = None
            else:
                image_lines = lines if all(_re_parse_image_line(ln, md) for ln in lines) else None
            if image_lines is not None:
                figs = []
                start_line = _src(t, file).line_start
                for k, ln in enumerate(image_lines):
                    img = _re_parse_image_line(ln, md)
                    figs.append(_figure(img, Src(file, start_line + k, start_line + k + 1)))
                if caption_text is not None or len(figs) > 1:
                    attrs: Attrs | None = None
                    end = start_line + len(image_lines) + (1 if caption_text is not None else 0)
                    cap_src = Src(file, end - 1, end)
                    cap_children: list[Token] = []
                    if caption_text is not None:
                        cap_children = md.parseInline(caption_text, env)[0].children or []
                        attrs = _pop_attrs(cap_children)
                        if attrs is not None:
                            attrs.src = cap_src
                    grp = FigureGroup(
                        src=Src(file, start_line, end),
                        id=attrs.id if attrs else None,
                        caption=_inlines(cap_children, src=cap_src),
                        items=figs,
                        caption_attrs=attrs,
                    )
                    for f in figs:
                        f.group = grp
                    out.append(grp)
                else:
                    out.append(figs[0])
                i += 3
            else:
                out.append(_para(t, inline, file))
                i += 3
        elif t.type == "dm_caption":
            if t.meta.get("for") == "table":
                for b in reversed(out):
                    if isinstance(b, Table):
                        cap_children = md.parseInline(t.content, env)[0].children or []
                        attrs = _pop_attrs(cap_children)
                        cap_src = _src(t, file)
                        if attrs is not None:
                            attrs.src = cap_src
                            if attrs.id:
                                b.id = attrs.id
                        b.caption = _inlines(cap_children, src=cap_src)
                        b.caption_src = cap_src
                        b.caption_attrs = attrs
                        break
            else:
                out.append(RawBlock(src=_src(t, file), raw=": " + t.content, kind="orphan_caption"))
            i += 1
        elif t.type == "table_open":
            tbl, i = _table(tokens, i, file, md, env)
            out.append(tbl)
        elif t.type in ("dm_math_block", "math_block"):
            src = _src(t, file)
            attrs = None
            if t.type == "dm_math_block" and t.meta.get("attrs"):
                attrs = split_attrs(t.meta["attrs"])
            if attrs is not None:
                attrs.src = Src(file, src.line_end - 1, src.line_end)
            out.append(
                Equation(
                    src=src,
                    id=attrs.id if attrs else None,
                    latex=t.content,
                    sub=bool(attrs and attrs.flags.get("sub")),
                    attrs=attrs,
                )
            )
            i += 1
        elif t.type in ("bullet_list_open", "ordered_list_open"):
            lst, i = _list(tokens, i, file, ordered=t.type == "ordered_list_open")
            out.append(lst)
        elif t.type == "blockquote_open":
            quote, i = _quote(tokens, i, file)
            out.append(quote)
        elif t.type == "fence":
            out.append(
                CodeBlock(src=_src(t, file), text=t.content.rstrip("\n"), lang=t.info.strip())
            )
            i += 1
        elif t.type == "html_block":
            content = t.content.strip()
            if content.startswith("<!--") and content.endswith("-->"):
                out.append(Comment(src=_src(t, file), text=content[4:-3].strip()))
            else:
                out.append(RawBlock(src=_src(t, file), raw=t.content, kind="html_block"))
            i += 1
        elif t.type == "dm_pagebreak":
            out.append(PageBreak(src=_src(t, file)))
            i += 1
        elif t.type in ("hr", "code_block"):
            out.append(RawBlock(src=_src(t, file), raw=t.content or t.markup, kind=t.type))
            i += 1
        else:
            out.append(RawBlock(src=_src(t, file), raw=t.content or "", kind=t.type))
            i += 1
    return out


def _figure(img: Token, s: Src) -> Figure:
    attrs = img.meta.get("attrs")
    if attrs is not None:
        attrs.src = s
    values = attrs.values if attrs else {}
    return Figure(
        src=s,
        id=attrs.id if attrs else None,
        caption=_inlines(img.children or [], src=s),
        src_path=unquote(img.attrGet("src") or ""),
        width=values.get("width"),
        height=values.get("height"),
        align=values.get("align"),
        attrs=attrs,
    )


def _re_parse_image_line(line: str, md: MarkdownIt) -> Token | None:
    """一行 ``[前缀文字] ![alt](src){attrs}``（图片前可有子图标号文字）→ image token；否则 None。
    前缀文字（如"（a）输入"）并入 alt 作为子图题。行末的 ``{…}`` 若切不净，整行不算图片行。"""
    stripped = line.strip()
    m = re.search(r"!\[([^\]]*)\]\(([^)\s]+)(\s+\"[^\"]*\")?\)\s*(\{[^{}\n]*\})?\s*$", stripped)
    if not m:
        return None
    prefix = stripped[: m.start()].strip()
    alt = (prefix + " " + m.group(1)).strip() if prefix else m.group(1)
    sub = md.parse(f"![{alt}]({m.group(2)})\n")
    if (
        len(sub) == 3
        and sub[1].type == "inline"
        and sub[1].children
        and sub[1].children[0].type == "image"
    ):
        img = sub[1].children[0]
        if m.group(4):
            attrs = split_attrs(m.group(4)[1:-1])
            if attrs is None:
                return None
            img.meta["attrs"] = attrs
            _sync_image_attrs(img, attrs)
        return img
    return None


def _pop_attrs(children: list[Token]) -> Attrs | None:
    """题注末尾的属性组 ``{#tab:id}``：从 inline 子 token 末尾摘掉合法组（切不净的不动，留在题注文字里）。"""
    if not children or children[-1].type != "text":
        return None
    attrs, rest = _trailing_attrs(children[-1].content)
    if attrs is None:
        return None
    if rest:
        children[-1].content = rest
    else:
        children.pop()
    return attrs


def _cell(tok: Token, s: Src, md: MarkdownIt, env: dict) -> Cell:
    """单元格：开头可带一个属性组 ``{colspan=2 valign=top} 文字``（ADR 009 / 010）。

    在**原始内容**上切，不在 inline 子 token 上切：花括号里若混进行内标记（``{.a*b*c}``），
    子 token 会被切碎，逐 token 找不到完整的组。切掉之后，剩余内容重新走一遍行内解析。
    """
    attrs = None
    m = LEADING_ATTR_RE.match(tok.content)
    if m:
        attrs = split_attrs(m.group(1))
        if attrs is not None:
            attrs.src = s
            rest = tok.content[m.end() :].lstrip()
            out: list[Token] = []
            if rest:
                md.inline.parse(rest, md, env, out)
            tok.children = out
    return Cell(attrs=attrs, children=_inlines(tok.children or [], src=s))


def _table(tokens: list[Token], i: int, file: str, md: MarkdownIt, env: dict) -> tuple[Table, int]:
    t = tokens[i]
    aligns: list[str | None] = []
    thead: list[list[Cell]] = []
    tbody: list[list[Cell]] = []
    current = thead
    row: list[Cell] = []
    row_line = (t.map or [0, 0])[
        0
    ]  # 当前行在源文件里的行号（0-based）：单元格属性组的诊断报到这一行
    j = i + 1
    while tokens[j].type != "table_close":
        tk = tokens[j]
        if tk.type in ("th_open", "td_open"):
            if tk.type == "th_open":
                al = (tk.attrs or {}).get("style", "")
                aligns.append(
                    "center"
                    if "center" in al
                    else "right"
                    if "right" in al
                    else "left"
                    if "left" in al
                    else None
                )
            row.append(_cell(tokens[j + 1], Src(file, row_line + 1, row_line + 2), md, env))
            j += 3
            continue
        if tk.type == "tr_close":
            current.append(row)
            row = []
            row_line += 1
        elif tk.type == "thead_close":
            current = tbody
            row_line += 1  # 表头与表体之间隔着一行 |---|---|
        j += 1
    # CommonMark 表格规则会把紧随其后的 ": 题注 {#id}" 行吞成一行正文（首格 ":" 开头、其余格空）。
    # 这里把它剥出来作为 caption，而不是让 dm_caption 规则处理（它在 table 之后运行，拿不到机会）。
    caption: list[Inl] | None = None
    caption_src: Src | None = None
    cap_id: str | None = None
    caption_attrs: Attrs | None = None
    ncols = len(aligns)
    if tbody:
        last = tbody[-1]
        first_cell = plain_text(last[0].children) if last and last[0] else ""
        rest_empty = all(not c.children for c in last[1:])
        if len(last) == ncols and first_cell.startswith(":") and rest_empty:
            tbody.pop()
            content = first_cell[1:].strip()
            cap_children = md.parseInline(content, env)[0].children or []
            caption_attrs = _pop_attrs(cap_children)
            # 源行：表格 map 的末行
            mp = t.map or [0, 0]
            caption_src = Src(file, mp[1], mp[1] + 1)
            caption = _inlines(cap_children, src=caption_src)
            if caption_attrs is not None:
                caption_attrs.src = caption_src
                cap_id = caption_attrs.id
    tbl = Table(
        src=_src(t, file),
        id=cap_id,
        caption=caption,
        caption_src=caption_src,
        header=thead,
        aligns=aligns,
        rows=tbody,
        caption_attrs=caption_attrs,
    )
    return tbl, j + 1


def _list(tokens: list[Token], i: int, file: str, *, ordered: bool) -> tuple[ListBlock, int]:
    """递归解析列表：每个 list_item 的内容是一组块（段落 / 嵌套列表 / 代码块等）。"""
    start_tok = tokens[i]
    items: list[list[Block]] = []
    cur: list[Block] = []
    j = i + 1
    start = start_tok.attrGet("start") if ordered else None
    while tokens[j].type not in ("bullet_list_close", "ordered_list_close"):
        tk = tokens[j]
        if tk.type == "list_item_open":
            cur = []
            j += 1
            continue
        if tk.type == "list_item_close":
            items.append(cur)
            j += 1
            continue
        if tk.type in ("bullet_list_open", "ordered_list_open"):
            nested, j = _list(tokens, j, file, ordered=tk.type == "ordered_list_open")
            cur.append(nested)
            continue
        if tk.type == "paragraph_open":
            cur.append(_para(tk, tokens[j + 1], file))
            j += 3
            continue
        if tk.type == "fence":
            cur.append(
                CodeBlock(src=_src(tk, file), text=tk.content.rstrip("\n"), lang=tk.info.strip())
            )
            j += 1
            continue
        # 其他 token（html_block 等）在此层罕见；保留原文
        cur.append(RawBlock(src=_src(tk, file), raw=tk.content or "", kind=tk.type))
        j += 1
    start_n = int(start) if start else 1
    return ListBlock(src=_src(start_tok, file), ordered=ordered, items=items, start=start_n), j + 1


def _quote(tokens: list[Token], i: int, file: str) -> tuple[Quote, int]:
    items: list[Block] = []
    j = i + 1
    while tokens[j].type != "blockquote_close":
        tk = tokens[j]
        if tk.type == "paragraph_open":
            items.append(_para(tk, tokens[j + 1], file))
        j += 1
    return Quote(src=_src(tokens[i], file), items=items), j + 1


def _inlines(children: list[Token], *, in_table: bool = False, src: Src | None = None) -> list[Inl]:
    out: list[Inl] = []
    stack: list[list[Inl]] = [out]
    for t in children:
        if t.type == "text":
            _emit_text(stack[-1], t.content)
        elif t.type == "code_inline":
            stack[-1].append(Code(text=t.content))
        elif t.type == "math_inline":
            stack[-1].append(Math(latex=t.content))
        elif t.type == "softbreak":
            stack[-1].append(SoftBreak())
        elif t.type == "hardbreak":
            stack[-1].append(Raw(raw="  ", kind="hardbreak"))
        elif t.type == "strong_open":
            node = Emph(kind="strong", children=[])
            stack[-1].append(node)
            stack.append(node.children)
        elif t.type == "em_open":
            node = Emph(kind="em", children=[])
            stack[-1].append(node)
            stack.append(node.children)
        elif t.type in ("strong_close", "em_close"):
            if len(stack) > 1:
                stack.pop()
        elif t.type == "link_open":
            node = Link(href=t.attrGet("href") or "", children=[])
            stack[-1].append(node)
            stack.append(node.children)
        elif t.type == "link_close":
            if len(stack) > 1:
                stack.pop()
        elif t.type == "dm_span":
            attrs = t.meta.get("attrs")
            if attrs is None:  # 不该发生：规则只在切得净时产出 dm_span
                stack[-1].append(Raw(raw=f"[{t.content}]", kind=t.type))
                continue
            if attrs.src is None:
                attrs.src = src  # 行内 token 不带行号：片段的诊断报到所属块
            if CITE_RE.fullmatch(f"[{t.content}]"):
                # 整个片段就是一个引用（[@fig:a]{.hei}）：按引用处理，不能把引用降成普通文字
                inner: list[Inl] = []
                _emit_text(inner, f"[{t.content}]")
                children = inner
            else:
                children = _inlines(t.children or [], src=src)
            stack[-1].append(Span(attrs=attrs, children=children))
        elif t.type == "image":
            stack[-1].append(Raw(raw=f"![{t.content}]({t.attrGet('src')})", kind="inline_image"))
        elif t.type == "html_inline":
            if t.content.strip().lower() in ("<br>", "<br/>", "<br />"):
                stack[-1].append(LineBreak())
            else:
                stack[-1].append(Raw(raw=t.content, kind="html_inline"))
        else:
            stack[-1].append(Raw(raw=t.content or "", kind=t.type))
    return out


def _emit_text(buf: list[Inl], text: str, *, in_table: bool = False) -> None:
    """把 text token 里的 [@...] 拆成 XRef / Cite。"""
    pos = 0
    for m in CITE_RE.finditer(text):
        if m.start() > pos:
            _push_text(buf, text[pos : m.start()])
        inner = m.group(1)
        keys = [k.strip().lstrip("@") for k in inner.split(";")]
        single = XREF_ONE.match(keys[0]) if len(keys) == 1 else None
        if single:
            # 任何 kind:name 都发射 XRef；kind 是否合法由编号引擎按 profile [xref] 判定（XREF/UNKNOWN-KIND）
            buf.append(
                XRef(
                    kind=single.group(1),
                    target=single.group(2),
                    sub=single.group(3),
                    raw=m.group(0),
                )
            )
        else:
            buf.append(Cite(keys=keys, raw=m.group(0)))
        pos = m.end()
    if pos < len(text):
        _push_text(buf, text[pos:])


def _push_text(buf: list[Inl], text: str) -> None:
    if not text:
        return
    if buf and isinstance(buf[-1], Text):
        buf[-1].text += text
    else:
        buf.append(Text(text=text))


def resolve_image_path(md_file: str, src_path: str, *, base: str = "file", root: str = ".") -> str:
    """把图片路径归一为相对项目根的 POSIX 路径（不检查存在性）。"""
    if "://" in src_path or src_path.startswith("data:"):
        return src_path
    p = PurePosixPath(src_path)
    if base == "file":
        return str(PurePosixPath(md_file).parent / p)
    return str(PurePosixPath(root) / p)
