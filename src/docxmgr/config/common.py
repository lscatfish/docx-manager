"""各配置文件共用的结构片段。"""

from __future__ import annotations

from .schema import Bool, Enum, Int, Str, Table

ROLE_DEF = Table(
    {
        "renderer": Enum(("markdown", "cover", "toc", "bibliography"), default="markdown"),
        "title": Str(),  # 生成型角色（toc/bibliography）的显示标题
        "section": Enum(("new", "continuous"), default="new"),
        "page_numbering": Enum(("none", "lowerRoman", "upperRoman", "decimal"), default="decimal"),
        "restart_numbering": Bool(default=False),
        "toc": Bool(default=True),  # 其标题是否进入目录
        "toc_level": Int(1, 3, default=1),  # 部件标题在目录中的级别（不编号时）
        "numbered": Bool(default=True),  # 标题是否参与自动编号
        "label_pattern": Str(default="{n}"),  # 章/附录标签模式
        "verbatim": Bool(default=False),  # 段落原样：不做 TEXT 规则、不合并软换行
    }
)

RENDERERS = ("markdown", "cover", "toc", "bibliography")
PAGE_NUMBERINGS = ("none", "lowerRoman", "upperRoman", "decimal")
