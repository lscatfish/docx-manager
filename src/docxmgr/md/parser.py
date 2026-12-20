"""受限 Markdown 解析：markdown-it-py AST → 中立文档模型（ADR 002，规格见 docs/markdown-spec.md）。

解析器配置：
- CommonMark + table；**关闭** lheading / hr / code（缩进代码块）；
- **开启** html 仅为了拿到 html_block / html_inline token 以便**拒绝**它们（注释与表内 <br> 除外）；
- dollarmath 行内公式；独立公式由自定义规则拦截以支持结尾 ``{#eq:id sub}``；
- 自定义块规则：dm_math_block、dm_caption（表/图组后的 ``: 题注``）、dm_pagebreak。

后处理（core 层之后，在 token 流上）：标题 ``{#id}``、图片属性块、图组识别。
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from markdown_it.token import Token
from mdit_py_plugins.dollarmath import dollarmath_plugin

from .model import (
    Block,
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
    Src,
    Table,
    Text,
    XRef,
)

ATTR_BODY = r"[^{}\n]*"
ATTR_RE = re.compile(rf"\s*\{{({ATTR_BODY})\}}\s*$")
ID_PATTERN = r"(?:[a-z]+:)?[A-Za-z0-9_-]+"  # "sec:overview" 或裸 slug
HEADING_ID_RE = re.compile(rf"\s*\{{#({ID_PATTERN})\}}\s*$")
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
    md.block.ruler.before("fence", "dm_pagebreak", _pagebreak_rule, {"alt": ["paragraph"]})
    md.block.ruler.before(
        "table",
        "dm_math_block",
        _math_block_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.block.ruler.after("table", "dm_caption", _caption_rule)
    return md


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

    tokens = md.parse(text.replace("\r\n", "\n"))
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            _split_heading_id(tokens[i + 1], t)
        elif t.type == "inline" and t.children:
            _attach_trailing_attrs(t)
    doc.blocks = _convert(tokens, file)
    # 表格源行：markdown-it 会静默截断/补齐单元格，lint 需要原始行来数列数
    for b in doc.blocks:
        if isinstance(b, Table) and b.raw_rows is None:
            b.raw_rows = lines[b.src.line_start - 1 : b.src.line_end - 1]
    return doc


def _attach_trailing_attrs(inline: Token) -> None:
    """``![alt](src){#id width=..}``：markdown-it 把 ``{…}`` 留作 text 子 token；把它并入前一个 image token 的 attrs。"""
    children = inline.children
    for k in range(len(children) - 1, 0, -1):
        t = children[k]
        if t.type != "text":
            continue
        m = ATTR_RE.search(t.content)
        if not m or children[k - 1].type != "image":
            continue
        attrs = _parse_attrs(m.group(1))
        img = children[k - 1]
        for key, val in attrs.items():
            img.attrs[key] = val
        t.content = t.content[: m.start()].rstrip()
        if not t.content:
            children.pop(k)


def _split_heading_id(inline: Token, heading_open: Token) -> None:
    if not inline.children:
        return
    last = inline.children[-1]
    if last.type != "text":
        return
    m = HEADING_ID_RE.search(last.content)
    if not m:
        return
    last.content = last.content[: m.start()].rstrip()
    if not last.content:
        inline.children.pop()
    heading_open.meta["id"] = m.group(1)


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


def _convert(tokens: list[Token], file: str) -> list[Block]:
    out: list[Block] = []
    i = 0
    n = len(tokens)
    while i < n:
        t = tokens[i]
        if t.type == "heading_open":
            out.append(
                Heading(
                    src=_src(t, file),
                    level=int(t.tag[1:]),
                    id=t.meta.get("id"),
                    children=_inlines(tokens[i + 1].children or []),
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
                if all(_re_parse_image_line(ln) for ln in lines[:-1]):
                    caption_text = lines[-1].strip()[1:].strip()
                    image_lines = lines[:-1]
                else:
                    image_lines = None
            else:
                image_lines = lines if all(_re_parse_image_line(ln) for ln in lines) else None
            if image_lines is not None:
                figs = []
                start_line = _src(t, file).line_start
                for k, ln in enumerate(image_lines):
                    img = _re_parse_image_line(ln)
                    figs.append(_figure(img, Src(file, start_line + k, start_line + k + 1)))
                if caption_text is not None or len(figs) > 1:
                    cap_children: list[Token] = []
                    attrs: dict = {}
                    end = start_line + len(image_lines) + (1 if caption_text is not None else 0)
                    if caption_text is not None:
                        cap_children = make_parser().parseInline(caption_text)[0].children or []
                        attrs = _pop_attrs(cap_children)
                    grp = FigureGroup(
                        src=Src(file, start_line, end),
                        id=attrs.get("id"),
                        caption=_inlines(cap_children),
                        items=figs,
                    )
                    for f in figs:
                        f.group = grp
                    out.append(grp)
                else:
                    out.append(figs[0])
                i += 3
            else:
                out.append(Para(src=_src(t, file), children=_inlines(tokens[i + 1].children or [])))
                i += 3
        elif t.type == "dm_caption":
            if t.meta.get("for") == "table":
                for b in reversed(out):
                    if isinstance(b, Table):
                        cap_children = make_parser().parseInline(t.content)[0].children or []
                        attrs = _pop_attrs(cap_children)
                        b.caption = _inlines(cap_children)
                        b.caption_src = _src(t, file)
                        if attrs.get("id"):
                            b.id = attrs["id"]
                        break
            else:
                out.append(RawBlock(src=_src(t, file), raw=": " + t.content, kind="orphan_caption"))
            i += 1
        elif t.type == "table_open":
            tbl, i = _table(tokens, i, file)
            out.append(tbl)
        elif t.type in ("dm_math_block", "math_block"):
            attrs = _parse_attrs(t.meta.get("attrs", "")) if t.type == "dm_math_block" else {}
            out.append(
                Equation(src=_src(t, file), id=attrs.get("id"), latex=t.content, sub="sub" in attrs)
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
    attrs = dict(img.attrs or {})
    src_path = unquote(attrs.get("src", ""))
    return Figure(
        src=s,
        id=attrs.get("id"),
        caption=_inlines(img.children or []),
        src_path=src_path,
        width=attrs.get("width"),
        height=attrs.get("height"),
    )


def _re_parse_image_line(line: str) -> Token | None:
    """一行 ``[前缀文字] ![alt](src){attrs}``（图片前可有子图标号文字）→ image token；否则 None。
    前缀文字（如"（a）输入"）并入 alt 作为子图题。"""
    stripped = line.strip()
    m = re.search(r"!\[([^\]]*)\]\(([^)\s]+)(\s+\"[^\"]*\")?\)\s*(\{[^{}\n]*\})?\s*$", stripped)
    if not m:
        return None
    prefix = stripped[: m.start()].strip()
    alt = (prefix + " " + m.group(1)).strip() if prefix else m.group(1)
    sub = make_parser().parse(f"![{alt}]({m.group(2)})\n")
    if (
        len(sub) == 3
        and sub[1].type == "inline"
        and sub[1].children
        and sub[1].children[0].type == "image"
    ):
        img = sub[1].children[0]
        if m.group(4):
            for key, val in _parse_attrs(m.group(4)[1:-1]).items():
                img.attrs[key] = val
        return img
    return None


def _pop_attrs(children: list[Token]) -> dict:
    """从 inline 子 token 末尾拆 ``{#id k=v}``。"""
    if not children:
        return {}
    last = children[-1]
    if last.type != "text":
        return {}
    m = ATTR_RE.search(last.content)
    if not m:
        return {}
    last.content = last.content[: m.start()].rstrip()
    if not last.content:
        children.pop()
    return _parse_attrs(m.group(1))


def _parse_attrs(s: str) -> dict:
    out: dict = {}
    for part in re.findall(
        rf"#{ID_PATTERN}|[A-Za-z_][A-Za-z0-9_]*(?:=\"[^\"]*\"|=[^\s}}]+)?|[A-Za-z0-9_-]+", s
    ):
        if part.startswith("#"):
            out["id"] = part[1:]
        elif "=" in part:
            k, v = part.split("=", 1)
            out[k] = v.strip('"')
        else:
            out[part] = True
    return out


def _table(tokens: list[Token], i: int, file: str) -> tuple[Table, int]:
    t = tokens[i]
    aligns: list[str | None] = []
    thead: list[list[list[Inl]]] = []
    tbody: list[list[list[Inl]]] = []
    current = thead
    row: list[list[Inl]] = []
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
            row.append(_inlines(tokens[j + 1].children or []))
            j += 3
            continue
        if tk.type == "tr_close":
            current.append(row)
            row = []
        elif tk.type == "thead_close":
            current = tbody
        j += 1
    # CommonMark 表格规则会把紧随其后的 ": 题注 {#id}" 行吞成一行正文（首格 ":" 开头、其余格空）。
    # 这里把它剥出来作为 caption，而不是让 dm_caption 规则处理（它在 table 之后运行，拿不到机会）。
    caption: list[Inl] | None = None
    caption_src: Src | None = None
    cap_id: str | None = None
    ncols = len(aligns)
    if tbody:
        last = tbody[-1]
        first_cell = "".join(getattr(c, "text", "") for c in last[0]) if last and last[0] else ""
        rest_empty = all(not c for c in last[1:])
        if len(last) == ncols and first_cell.startswith(":") and rest_empty:
            tbody.pop()
            content = first_cell[1:].strip()
            cap_children = make_parser().parseInline(content)[0].children or []
            attrs = _pop_attrs(cap_children)
            caption = _inlines(cap_children)
            cap_id = attrs.get("id")
            # 源行：表格 map 的末行
            mp = t.map or [0, 0]
            caption_src = Src(file, mp[1], mp[1] + 1)
    tbl = Table(
        src=_src(t, file),
        id=cap_id,
        caption=caption,
        caption_src=caption_src,
        header=thead,
        aligns=aligns,
        rows=tbody,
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
            cur.append(Para(src=_src(tk, file), children=_inlines(tokens[j + 1].children or [])))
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
            items.append(Para(src=_src(tk, file), children=_inlines(tokens[j + 1].children or [])))
        j += 1
    return Quote(src=_src(tokens[i], file), items=items), j + 1


def _inlines(children: list[Token], *, in_table: bool = False) -> list[Inl]:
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
