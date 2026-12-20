"""排版基准模板规格 template.toml：结构定义（ADR 004）。

模板 = 页面设置 + 默认字体 + 页眉页脚 + 命名样式列表 + 列表编号定义。
``template build`` 把它生成为样式完备的 .docx；``template measure`` 可从参考文档产出草稿。
"""

from __future__ import annotations

from ..config.schema import Bool, Enum, FileSchema, Float, Int, ListOf, Str, Table

ALIGN = Enum(("left", "center", "both", "right", "distribute"))
LINE_RULE = Enum(("exact", "auto", "atLeast"))

STYLE = Table(
    {
        "name": Str(required=True),
        "type": Enum(("paragraph", "character"), default="paragraph"),
        "based_on": Str(),
        "next": Str(),
        "east_asia": Str(),
        "latin": Str(),
        "size_pt": Float(4, 96),
        "bold": Bool(),
        "italic": Bool(),
        "color": Str(),  # RRGGBB
        "align": ALIGN,
        "line_pt": Float(4, 200),  # 固定/最小行距（磅）
        "line_multiple": Int(50, 300),  # 百分比：100 = 单倍；与 line_pt 二选一
        "line_rule": LINE_RULE,
        "space_before_pt": Int(0, 200, default=0),
        "space_after_pt": Int(0, 200, default=0),
        "first_line_chars": Int(0, 8),  # 首行缩进（字符数）
        "first_line_pt": Int(-200, 200),  # 或按磅（负值为悬挂）
        "left_chars": Int(0, 16),
        "right_chars": Int(0, 16),
        "keep_with_next": Bool(),
        "keep_together": Bool(),
        "keep_lines": Bool(),
        "outline_level": Int(0, 9),  # 9 = 明确不进目录
        "shading": Str(),  # 单元格/段落底纹 RRGGBB
        "bottom_border_eighth_pt": Int(0, 48),
        "underline": Bool(),
        "superscript": Bool(),  # 字符样式用：上标引用 [1]
        "numbering": Str(),  # 引用 [[numbering]] 的 id（列表样式）
    }
)

NUMBERING = Table(
    {
        "id": Str(required=True),
        "kind": Enum(
            ("bullet", "decimal", "lowerLetter", "lowerRoman", "decimalParen"), required=True
        ),
        "left_chars": Int(0, 16, default=2),
        "hanging_chars": Int(0, 16, default=1),
    }
)

TEMPLATE_SCHEMA = FileSchema(
    "template",
    (1,),
    {
        "template": Table(
            {
                "id": Str(required=True),
                "version": Str(required=True),
                "title": Str(required=True),
                "note": Str(),
            }
        ),
        "page": Table(
            {
                "size": Enum(("A4", "Letter", "custom"), default="A4"),
                "width_mm": Float(50, 1000),
                "height_mm": Float(50, 1000),
                "margin_mm": Table(
                    {
                        "top": Float(5, 100, required=True),
                        "bottom": Float(5, 100, required=True),
                        "left": Float(5, 100, required=True),
                        "right": Float(5, 100, required=True),
                    },
                    required=True,
                ),
                "gutter_mm": Float(0, 50, default=0),
                "header_mm": Float(5, 100, default=15),
                "footer_mm": Float(5, 100, default=15),
            }
        ),
        "defaults": Table(
            {
                "latin": Str(required=True),
                "east_asia": Str(required=True),
                "size_pt": Float(4, 96, required=True),
                "lang": Str(default="zh-CN"),
            }
        ),
        "header": Table(
            {
                "left": Str(default="", nonempty=False),
                "right": Str(default="", nonempty=False),
                "border_bottom_eighth_pt": Int(0, 48, default=0),
                "style": Str(required=True),
            }
        ),
        "footer": Table(
            {
                "text": Str(default="{{page}}"),
                "align": ALIGN,
                "style": Str(required=True),
            }
        ),
        "styles": ListOf(STYLE, min_len=1, required=True),
        "numbering": ListOf(NUMBERING),
    },
    doc="docx-manager 排版基准模板规格：页面、默认字体、页眉页脚、命名样式、列表编号。template build 的输入。",
)
