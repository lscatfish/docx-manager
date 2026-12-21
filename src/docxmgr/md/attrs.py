"""属性组（ADR 009 §2）：严格切分、位置白名单、取值校验。

三件事彼此独立，都可以单独调用：

1. ``split_attrs(body)``——花括号里的内容 → ``Attrs``。**整组必须能完整切成合法的项**，切不净就不是属性
   （调用方把它留在正文里）。这一步不看位置，也不认识 profile。
2. ``WHITELIST``——七个位置（标题 / 段落 / 行内片段 / 图片 / 公式 / 题注 / 单元格）各允许哪些项：
   哪些键、是否接受 ``#id``、接受哪一类命名变体。
3. ``validate_attrs(attrs, position, …)``——按白名单与取值规则给出问题列表（规则 ID、消息、期望写法）。
   "变体是否已声明""字体是否在模板里"是项目事实，由调用方查好传进来。

"已知的变体"只有一个查询点 ``known_variants(profile_data)``：之后扩展接口（ADR 011 的 variants 钩子）
往那里加来源，校验逻辑不用改。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from .model import Attrs

# ---------------- 切分 ----------------

ID_PATTERN = r"(?:[a-z]+:)?[A-Za-z0-9_-]+"  # "sec:overview" 或裸 slug
_KEY = r"[A-Za-z_][A-Za-z0-9_]*"
_BARE = r'[^\s{}"\']+'
_QUOTED = r'"[^"\n]*"'
# 变体名：不含空白 / 花括号 / 引号 / 等号，不以 . 或 # 开头（那两个另有含义）；可以是中文
VARIANT_NAME = r'[^\s{}"\'=.#][^\s{}"\'=]*'
VARIANT_NAME_RE = re.compile(rf"^{VARIANT_NAME}$")
VARIANT_KINDS = ("paragraph", "character")

_ITEM_RE = re.compile(
    rf"(?P<id>#{ID_PATTERN})|(?P<variant>\.{VARIANT_NAME})"
    rf"|(?P<key>{_KEY})(?:=(?P<value>{_QUOTED}|{_BARE}))?"
)
BOOL_VALUES = ("true", "false")


def split_attrs(body: str) -> Attrs | None:
    """花括号里的内容 → ``Attrs``；切不净（含空组 ``{}``）→ ``None``。

    项有四种：``#id``、``.名字``、``键``、``键=值``；值是不含空白 / 花括号 / 引号的裸串或双引号串。
    项之间必须有空白（``a.b`` 不算两项）。同一键写多次，后写的生效。
    """
    attrs = Attrs(raw=body)
    pos, n = 0, len(body)
    count = 0
    while pos < n:
        if body[pos].isspace():
            pos += 1
            continue
        m = _ITEM_RE.match(body, pos)
        if m is None or m.end() == pos:
            return None
        pos = m.end()
        if pos < n and not body[pos].isspace():
            return None
        count += 1
        if m.group("id") is not None:
            attrs.id = m.group("id")[1:]
        elif m.group("variant") is not None:
            name = m.group("variant")[1:]
            if name not in attrs.variants:
                attrs.variants.append(name)
        elif m.group("value") is not None:
            key = m.group("key")
            value = m.group("value")
            if value.startswith('"'):
                value = value[1:-1]
            if value in BOOL_VALUES:
                attrs.flags[key] = value == "true"
                attrs.values.pop(key, None)
            else:
                attrs.values[key] = value
                attrs.flags.pop(key, None)
        else:
            attrs.flags[m.group("key")] = True
            attrs.values.pop(m.group("key"), None)
    return attrs if count else None


def looks_like_attr(body: str) -> bool:
    """花括号组"像属性"的特征（ADR 009 §3.5）：含 ``=`` 或 ``:``，或以 ``.`` 开头。

    正文里合法的花括号（集合、JSON 之外的普通文字）一般不带这些特征，所以只有带特征的才提示写法可能不对。
    """
    stripped = body.strip()
    return "=" in body or ":" in body or stripped.startswith(".")


# ---------------- 位置白名单 ----------------

# Word 的高亮色名（w:highlight 的取值）
HIGHLIGHT_COLORS = (
    "yellow",
    "green",
    "cyan",
    "magenta",
    "blue",
    "red",
    "darkBlue",
    "darkCyan",
    "darkGreen",
    "darkMagenta",
    "darkRed",
    "darkYellow",
    "darkGray",
    "lightGray",
    "black",
    "white",
    "none",
)
ALIGN_PARAGRAPH = ("left", "center", "right", "both")
ALIGN_OBJECT = ("left", "center", "right")
VALIGN_CELL = ("top", "center", "bottom")


def _enum(names: tuple[str, ...]) -> Callable[[str], str | None]:
    def check(value: str) -> str | None:
        return None if value in names else f"应为 {' / '.join(names)} 之一"

    return check


def _number(value: str, unit: str, lo: float, hi: float) -> str | None:
    """``数字`` + 可选单位 + 范围；合法返回 None。"""
    m = re.fullmatch(rf"(\d+(?:\.\d+)?)({unit})?", value)
    if m is None:
        return f"应为数字{('，可带 ' + unit) if unit else ''}"
    x = float(m.group(1))
    if not lo <= x <= hi:
        return f"应在 {lo:g}–{hi:g} 之间（{x:g}）"
    return None


def _fixed_pt(value: str, lo: float, hi: float) -> str | None:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)pt", value)
    if m is None:
        return f"必须带单位，如 {lo:g}pt"
    x = float(m.group(1))
    if not lo <= x <= hi:
        return f"应在 {lo:g}–{hi:g} 磅之间（{x:g}）"
    return None


def _line(value: str) -> str | None:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(pt|x)", value)
    if m is None:
        return "必须带单位：固定值写 20pt，倍数写 1.5x"
    x = float(m.group(1))
    if m.group(2) == "pt":
        return None if 1 <= x <= 200 else f"固定行距应在 1–200 磅之间（{x:g}）"
    return None if 0.5 <= x <= 5 else f"倍数行距应在 0.5–5 之间（{x:g}）"


def _color(value: str) -> str | None:
    return None if re.fullmatch(r"[0-9A-Fa-f]{6}", value) else "应为六位十六进制、不带 #，如 FF0000"


def _length(value: str) -> str | None:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(mm|cm|px|%)?", value)
    if m is None:
        return "应为 数字 + 单位（mm / cm / px / %，单位可省略）"
    x = float(m.group(1))
    if x <= 0:
        return "应大于 0"
    if m.group(2) == "%" and x > 100:
        return "百分比不应超过 100"
    return None


def _span(value: str) -> str | None:
    return None if re.fullmatch(r"\d+", value) and 1 <= int(value) <= 999 else "应为 ≥ 1 的整数"


def _font(value: str) -> str | None:
    return None if value.strip() else "字体名不能为空"


@dataclass(frozen=True)
class KeySpec:
    """一个键的取值规则。``check`` 为 None 表示标志（只接受不写值或 true / false）。"""

    expected: str  # 期望写法：进诊断的"期望"
    check: Callable[[str], str | None] | None = None


_FLAG = "不写值（= 开）或 =true / =false"
FLAG = KeySpec(_FLAG)
FONT_KEYS = ("font", "font_latin", "font_eastasia")

CHARACTER_KEYS: dict[str, KeySpec] = {
    "font": KeySpec("模板里声明过的字体名，如 font=黑体", _font),
    "font_latin": KeySpec("模板里声明过的西文字体名", _font),
    "font_eastasia": KeySpec("模板里声明过的中文字体名", _font),
    "size": KeySpec("4–96（磅），如 size=12", lambda v: _number(v, "pt", 4, 96)),
    "bold": FLAG,
    "italic": FLAG,
    "underline": FLAG,
    "color": KeySpec("六位十六进制、不带 #，如 color=FF0000", _color),
    "superscript": FLAG,
    "subscript": FLAG,
    "highlight": KeySpec("Word 高亮色名，如 highlight=yellow", _enum(HIGHLIGHT_COLORS)),
}
PARAGRAPH_KEYS: dict[str, KeySpec] = {
    "align": KeySpec("left / center / right / both", _enum(ALIGN_PARAGRAPH)),
    "line": KeySpec("20pt（固定值）或 1.5x（倍数），必须带单位", _line),
    "before": KeySpec("带单位的磅值，如 before=6pt", lambda v: _fixed_pt(v, 0, 200)),
    "after": KeySpec("带单位的磅值，如 after=6pt", lambda v: _fixed_pt(v, 0, 200)),
    "indent": KeySpec("首行缩进字符数，≥ 0，如 indent=2", lambda v: _number(v, "", 0, 16)),
    "keep_next": FLAG,
    "keep_together": FLAG,
}
IMAGE_KEYS: dict[str, KeySpec] = {
    "width": KeySpec("数字 + 单位（mm / cm / px / %），如 width=100mm", _length),
    "height": KeySpec("数字 + 单位（mm / cm / px / %），如 height=50%", _length),
    "align": KeySpec("left / center / right", _enum(ALIGN_OBJECT)),
}
EQUATION_KEYS: dict[str, KeySpec] = {"sub": FLAG}
CELL_KEYS: dict[str, KeySpec] = {
    "colspan": KeySpec("≥ 1 的整数，如 colspan=2", _span),
    "rowspan": KeySpec("≥ 1 的整数，如 rowspan=2", _span),
    "align": KeySpec("left / center / right", _enum(ALIGN_OBJECT)),
    "valign": KeySpec("top / center / bottom", _enum(VALIGN_CELL)),
    # 多级表头：正文区的头几行其实是表头（ADR 010）。只接受 {header} 或 header=true
    "header": FLAG,
}
CAPTION_KEYS: dict[str, KeySpec] = {}

# 算"显式格式"的键（MD/ATTR-EXPLICIT 提示改用命名变体）：
# 行内片段的字符键 + 段落 / 标题的排版键。分页 / 编号 / 尺寸 / 单元格结构类的键不算，
# 图片 / 公式 / 题注 / 单元格上也没有"格式"可言。
EXPLICIT_KEYS = frozenset(CHARACTER_KEYS) | frozenset(
    k for k in PARAGRAPH_KEYS if k not in ("keep_next", "keep_together")
)
EXPLICIT_POSITIONS = frozenset(("heading", "paragraph", "span"))


@dataclass(frozen=True)
class Position:
    label: str  # 中文名，进诊断
    keys: dict[str, KeySpec]
    allow_id: bool = False  # 是否接受 #id
    variant_kind: str | None = None  # 接受哪一类命名变体；None = 不接受变体


WHITELIST: dict[str, Position] = {
    "heading": Position(
        "标题", {**PARAGRAPH_KEYS, "numbered": FLAG}, allow_id=True, variant_kind="paragraph"
    ),
    "paragraph": Position("段落", dict(PARAGRAPH_KEYS), variant_kind="paragraph"),
    "span": Position("行内片段", dict(CHARACTER_KEYS), variant_kind="character"),
    "image": Position("图片", dict(IMAGE_KEYS), allow_id=True),
    "equation": Position("公式", dict(EQUATION_KEYS), allow_id=True),
    "caption": Position("题注", dict(CAPTION_KEYS), allow_id=True),
    "cell": Position("单元格", dict(CELL_KEYS)),
}
POSITIONS = tuple(WHITELIST)
# 接受 #id 的位置（进"这里不接受 #id"的提示）
_ID_POSITIONS = tuple(p.label for p in WHITELIST.values() if p.allow_id)

# 值受 STRUCT/FIG-BAD-WIDTH 管的两个键：图片的 width / height 写法错了报这条既有规则，不另起 ATTR-BAD-VALUE
RULE_OVERRIDES: dict[tuple[str, str], str] = {
    ("image", "width"): "STRUCT/FIG-BAD-WIDTH",
    ("image", "height"): "STRUCT/FIG-BAD-WIDTH",
}


# ---------------- 校验 ----------------


@dataclass(frozen=True)
class AttrProblem:
    """一条属性问题。``rule_id`` 是 ADR 009 §4 的规则；``item`` 是出问题的那一项（如 ``.kai``、``size=200``）。"""

    rule_id: str
    message: str
    expected: str
    item: str


@dataclass(frozen=True)
class Variant:
    """一个已声明的命名变体（profile ``[variants.<名>]``）。"""

    name: str
    kind: str  # "paragraph" | "character"
    style: str  # 模板里的样式名
    description: str = ""


def _item_of(attrs: Attrs, key: str) -> str:
    if key in attrs.values:
        value = attrs.values[key]
        shown = f'"{value}"' if re.search(r"\s", value) else value
        return f"{key}={shown}"
    return key if attrs.flags.get(key) else f"{key}=false"


def validate_attrs(
    attrs: Attrs,
    position: str,
    *,
    variants: Mapping[str, Variant] | None = None,
    fonts: Mapping[str, object] | Iterable[str] | None = None,
) -> list[AttrProblem]:
    """按位置白名单与取值规则校验一个属性组。

    ``variants``：已声明的命名变体（``known_variants`` 的结果）；``fonts``：模板字体集合（小写），
    为空表示拿不到依据（模板读不出来），这时不判字体。两者都只影响各自的规则，不传就是"什么都没声明"。
    """
    spec = WHITELIST[position]
    variants = variants or {}
    font_set = {str(f).lower() for f in fonts} if fonts else set()
    problems: list[AttrProblem] = []

    if attrs.id is not None and not spec.allow_id:
        problems.append(
            AttrProblem(
                "MD/ATTR-UNKNOWN-KEY",
                f"{spec.label}不接受 #id（#{attrs.id}）：ID 只能标在{' / '.join(_ID_POSITIONS)}上",
                f"#id 只用于{' / '.join(_ID_POSITIONS)}",
                f"#{attrs.id}",
            )
        )

    allowed_items = _allowed_text(spec)
    for name in attrs.variants:
        item = f".{name}"
        declared = variants.get(name)
        if declared is None:
            problems.append(
                AttrProblem(
                    "MD/ATTR-UNKNOWN-VARIANT",
                    f"变体 {item} 没有在 profile 的 [variants] 里声明",
                    "在 profile 里声明 [variants.<名>]（kind、style），或改用显式键",
                    item,
                )
            )
        elif spec.variant_kind is None:
            problems.append(
                AttrProblem(
                    "MD/ATTR-UNKNOWN-KEY",
                    f"{spec.label}不接受命名变体 {item}",
                    allowed_items,
                    item,
                )
            )
        elif declared.kind != spec.variant_kind:
            problems.append(
                AttrProblem(
                    "MD/ATTR-VARIANT-KIND",
                    f"变体 {item} 是{_kind_label(declared.kind)}变体，不能用在{spec.label}上",
                    "行内片段用字符类（character）变体；段落和标题用段落类（paragraph）变体",
                    item,
                )
            )

    explicit: list[str] = []
    counts_explicit = position in EXPLICIT_POSITIONS
    for key in list(attrs.flags) + [k for k in attrs.values if k not in attrs.flags]:
        item = _item_of(attrs, key)
        k = spec.keys.get(key)
        if k is None:
            problems.append(
                AttrProblem(
                    "MD/ATTR-UNKNOWN-KEY",
                    f"{spec.label}不接受 {item}",
                    allowed_items,
                    item,
                )
            )
            continue
        if counts_explicit and key in EXPLICIT_KEYS:
            explicit.append(key)
        value = attrs.values.get(key)
        reason: str | None = None
        if k.check is None:
            if value is not None:
                reason = "只接受 true / false，或不写值"
            elif key == "header" and attrs.flags.get(key) is False:
                reason = "不想要表头就不写这一项（只接受 {header} 或 header=true）"
            else:
                continue
        elif value is None:
            reason = f"需要值，如 {k.expected}"
        else:
            reason = k.check(value)
            if reason is None and key in FONT_KEYS and font_set and value.lower() not in font_set:
                problems.append(
                    AttrProblem(
                        "MD/ATTR-FONT-UNKNOWN",
                        f"字体 {value!r} 不在模板的字体集合里（拼写错误，或模板没有这种字体）",
                        "模板里声明过的字体：" + "、".join(sorted(font_set)),
                        item,
                    )
                )
                continue
        if reason is not None:
            # 图片的 width / height 的值写错了报既有的 STRUCT/FIG-BAD-WIDTH；没给值不算，那是"需要值"
            rule_id = (
                (RULE_OVERRIDES.get((position, key)) or "MD/ATTR-BAD-VALUE")
                if value
                else "MD/ATTR-BAD-VALUE"
            )
            if rule_id == "STRUCT/FIG-BAD-WIDTH":
                what = "图片宽度" if key == "width" else "图片高度"
                message = f"{what}写法无法识别：{value!r}"
            else:
                message = f"{item}：{reason}"
            problems.append(AttrProblem(rule_id, message, k.expected, item))

    if explicit:
        problems.append(
            AttrProblem(
                "MD/ATTR-EXPLICIT",
                f"用了显式格式键：{'、'.join(explicit)}",
                "团队规范里有的格式优先用命名变体（profile [variants]）；一次性的格式才直接写键",
                " ".join(_item_of(attrs, k) for k in explicit),
            )
        )
    return problems


def _allowed_text(spec: Position) -> str:
    """诊断的"期望"：该位置能写什么，按人书写的顺序列（#id、变体、然后是键）。"""
    items = ["#id"] if spec.allow_id else []
    if spec.variant_kind:
        items.append(f".变体名（{_kind_label(spec.variant_kind)}）")
    items.extend(spec.keys)
    return f"{spec.label}可用：" + " ".join(items)


def _kind_label(kind: str) -> str:
    return "段落类" if kind == "paragraph" else "字符类"


# ---------------- 已知的变体：唯一查询点 ----------------


def profile_variants(profile_data: Mapping) -> dict[str, Variant]:
    """从 profile 的 ``[variants.<名>]`` 读出命名变体（``kind``、``style``、``description``）。"""
    out: dict[str, Variant] = {}
    table = profile_data.get("variants") if isinstance(profile_data, Mapping) else None
    for name, v in table.items() if isinstance(table, Mapping) else ():
        if isinstance(v, Mapping):
            out[str(name)] = Variant(
                str(name),
                str(v.get("kind", "")),
                str(v.get("style", "")),
                str(v.get("description", "") or ""),
            )
    return out


def known_variants(profile_data: Mapping) -> dict[str, Variant]:
    """已知的命名变体：名字 → 声明。**"哪些变体是已知的"只在这里决定。**

    现在来源只有 profile 的 ``[variants]``。扩展接口（ADR 011）的 variants 钩子会带进扩展自己登记的变体，
    到时改这一个函数，``validate_attrs`` 与 lint / build 都不用动。
    """
    return profile_variants(profile_data)
