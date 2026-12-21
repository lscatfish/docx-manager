"""内置规则目录：每条规则的元数据（唯一定义处）。

实现进度用 ``status`` 标注：``active`` 已有检查实现；``planned`` 仅登记、尚未实现
（文档里标"计划中"，避免"规则存在但永不触发"的误解）。
"""

from __future__ import annotations

from .rules import REGISTRY, RuleDef, Severity, rule

# 便捷构造


def _r(
    rule_id: str,
    title: str,
    desc: str,
    *,
    default: Severity = Severity.ERROR,
    min_level: Severity = Severity.INFO,
    fixable: bool = False,
    category: str = "TOOL",
    layer: str = "core",
    params: dict | None = None,
    status: str = "planned",
) -> None:
    rule(
        rule_id,
        title,
        desc,
        default=default,
        min_level=min_level,
        fixable=fixable,
        category=category,
        layer=layer,
        params=params,
    )
    STATUS[rule_id] = status


STATUS: dict[str, str] = {}


def _rows(items):
    """允许省略第 4 项（kw 为空）。"""
    for row in items:
        rid, title, desc, *rest = row
        yield rid, title, desc, (rest[0] if rest else {})


# ---------------- CFG：配置与清单（TOOL，不可关闭） ----------------
for rid, title, desc in [
    (
        "CFG/SCHEMA",
        "配置文件结构",
        "TOML 结构不符合 schema：未知键、类型错误、缺必填项、schema_version 不支持",
    ),
    ("CFG/TOML-SYNTAX", "TOML 语法", "TOML 解析失败"),
    ("CFG/PATH-ESCAPES-ROOT", "路径越出项目根", "路径含 .. 或为绝对路径，越出项目根目录"),
    ("CFG/FILE-NOT-FOUND", "文件不存在", "清单引用的 source/template/profile/资产文件不存在"),
    ("CFG/DUP-PART-ID", "部件 ID 重复", "[[parts]] 的 id 必须全项目唯一"),
    ("CFG/DUP-ASSET-ID", "资产 ID 重复", "assets.toml 的 id 必须唯一"),
    ("CFG/UNKNOWN-ROLE", "未知角色", "parts[].role 未在 profile.roles 或项目 roles 中定义"),
    (
        "CFG/TEMPLATE-HASH-MISMATCH",
        "基准模板哈希不符",
        "模板文件 sha256 与清单登记不一致（母版被替换或损坏）",
    ),
    (
        "CFG/TEMPLATE-LFS-POINTER",
        "基准模板是 LFS 指针",
        "templates/ 下的 .docx 只剩 Git LFS 指针而非本体（模板没拉下来）",
    ),
    ("CFG/PROFILE-VERSION", "profile 版本", "清单锁定的 profile 版本与实际不符"),
    ("CFG/PROFILE-NOT-FOUND", "profile 不存在", "内置 profile 名未登记，或 profile 路径不存在"),
    ("CFG/RULE-UNKNOWN", "未知规则", "覆盖了一个不存在的规则 ID"),
    (
        "CFG/RULE-LEVEL-LOCKED",
        "规则级别被锁定",
        "请求的级别低于该规则允许的最低级别（保护类规则不可关闭或降级）",
    ),
    ("CFG/RULE-LEVEL-INVALID", "级别值非法", "级别应为 error/warn/info/off"),
    ("CFG/PART-NO-SOURCE", "角色缺少 source", "需要 Markdown 内容的角色未给出 source"),
]:
    _r(rid, title, desc, default=Severity.ERROR, min_level=Severity.ERROR, status="active")

# ---------------- MD：受限 Markdown 方言（TOOL） ----------------
for rid, title, desc, kw in _rows(
    [
        ("MD/RAW-HTML", "原始 HTML", "除 <!-- 注释 --> 外的原始 HTML 不支持", {}),
        (
            "MD/UNKNOWN-EXTENSION",
            "未知扩展标记",
            ":::、%%、出现在白名单之外位置的 {…}（紧随段落、被当作段落属性的 {…} 行除外）",
        ),
        ("MD/UNSUPPORTED-FOOTNOTE", "脚注不支持", "[^…] 语法不支持", {}),
        ("MD/UNSUPPORTED-STRIKE", "删除线不支持", "~~ 语法不支持", {}),
        ("MD/UNSUPPORTED-HR", "水平线不支持", "--- / *** 水平线不支持", {}),
        ("MD/UNSUPPORTED-REF-IMAGE", "引用式图片不支持", "![…][ref] 语法不支持", {}),
        ("MD/UNSUPPORTED-REF-DEF", "引用定义不支持", "[ref]: url 语法不支持", {}),
        (
            "MD/UNSUPPORTED-ENTITY",
            "HTML 实体",
            "&xxx; 实体不支持（行内代码除外）",
            {"default": Severity.WARN, "fixable": True},
        ),
        (
            "MD/UNSUPPORTED-HARD-BREAK",
            "硬回车",
            "行尾两空格或反斜杠的硬换行不支持（不用软回车垫行）",
            {"fixable": True},
        ),
        (
            "MD/HEADING-NUMBER-HANDWRITTEN",
            "标题手写编号",
            "标题文字以编号开头（如 # 3.1 总体设计）；显示号由工具自动生成",
            {"fixable": True},
        ),
        ("MD/EMPTY-HEADING", "空标题", "标题文字为空", {}),
        (
            "MD/INDENTED-BLOCK",
            "行首缩进",
            "行首 ≥4 空格（可能是想写代码块）",
            {"default": Severity.WARN},
        ),
        ("MD/SETEXT-HEADING", "Setext 标题", "下划线式标题不支持，请用 ATX（#）", {}),
        (
            "MD/CRLF",
            "CRLF 换行",
            "文件使用 CRLF 换行（建议统一 LF 并用 .gitattributes 固定）",
            {"default": Severity.INFO},
        ),
        ("MD/BOM", "UTF-8 BOM", "文件开头有 BOM", {"default": Severity.INFO, "fixable": True}),
        (
            "MD/TAB",
            "制表符",
            "源稿中使用制表符（用空格）",
            {"default": Severity.WARN, "fixable": True},
        ),
        (
            "MD/FILE-NOT-IN-MANIFEST",
            "未入清单的源文件",
            "项目里的 .md 没有被任何 [[parts]] 引用（写作要点/过程稿不应放在源码目录或应显式忽略）",
            {"default": Severity.WARN},
        ),
        (
            "MD/LEGACY-EMBED",
            "旧式双括号图片",
            "![[path]] 为旧拼法，应写 ![题注](path)",
            # 不可自动修：改写需要题注文字与稳定 ID，二者都无法从路径确定（H8：只做确定性修订）
            {"category": "LEGACY", "layer": "project", "fixable": False},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- MD/ATTR：属性语法（ADR 009 §4）----------------
# 全部不可 --fix：改成什么要人判断（换哪个变体、值该是多少）。
for rid, title, desc, kw in _rows(
    [
        (
            "MD/ATTR-UNKNOWN-KEY",
            "属性键不适用",
            "键 / #id / 变体不在该位置的属性白名单里（如图片上写 float=right、段落末尾写 style=compact）",
        ),
        (
            "MD/ATTR-BAD-VALUE",
            "属性值不合法",
            "值不符合单位 / 范围 / 枚举要求（size 4–96 磅、line 必须带 pt 或 x、color 六位十六进制等）",
        ),
        (
            "MD/ATTR-UNKNOWN-VARIANT",
            "未声明的命名变体",
            ".名字 没有在 profile 的 [variants] 里声明",
            {"layer": "profile"},
        ),
        (
            "MD/ATTR-VARIANT-KIND",
            "变体种类不符",
            "段落类变体用在行内片段上，或字符类变体用在段落 / 标题上",
            {"layer": "profile"},
        ),
        (
            "MD/ATTR-FONT-UNKNOWN",
            "字体不在模板里",
            "font / font_latin / font_eastasia 指定的字体不在基准模板的字体集合里（拼写错误，或模板外的字体）",
            {"default": Severity.WARN},
        ),
        (
            "MD/ATTR-EXPLICIT",
            "使用了显式格式键",
            "行内片段或段落写了显式格式键（font / size / bold / align / line …）；团队规范里有的格式建议用命名变体",
            {"default": Severity.INFO},
        ),
        (
            "MD/ATTR-SUSPECT",
            "像属性但写错了",
            "花括号组像属性（紧跟 ] 之后，或行末且含 = / : / 以 . 开头）但切不成合法的项；已按文字处理",
            {"default": Severity.WARN},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- STRUCT：结构 ----------------
for rid, title, desc, kw in _rows(
    [
        (
            "STRUCT/DUP-ID",
            "ID 重复",
            "章/节/图/表/公式 ID 全项目唯一",
            {"min_level": Severity.ERROR},
        ),
        (
            "STRUCT/HEADING-DEPTH",
            "标题层级过深",
            "标题层级超过 profile heading.max_depth",
            {"layer": "profile"},
        ),
        ("STRUCT/HEADING-SKIP", "标题层级跳跃", "不允许从一级直接跳到三级", {}),
        ("STRUCT/PART-TITLE-MISMATCH", "部件标题不符", "文件 H1 与清单 title 不一致", {}),
        ("STRUCT/FIG-WITHOUT-CAPTION", "图缺少题注", "图片的 alt 文本（题注）为空", {}),
        (
            "STRUCT/CAPTION-DETACHED",
            "题注与表格分离",
            "表格后的 ': 题注' 与表格之间有空行，将不被识别为题注",
            {"default": Severity.WARN},
        ),
        (
            "STRUCT/TABLE-COLUMN-COUNT",
            "表格列数不一致",
            "某行列数与表头不一致（解析器会静默截断多出的列）",
            {},
        ),
        (
            "STRUCT/LIST-DEPTH",
            "列表嵌套过深",
            "列表嵌套层级超过 profile list.max_depth",
            {"layer": "profile"},
        ),
        (
            "STRUCT/EQ-WITHOUT-ID",
            "公式缺少 ID",
            "被引用的独立公式必须有 {#eq:id}",
            {"default": Severity.WARN},
        ),
        (
            "STRUCT/CONSECUTIVE-BLANK-LINES",
            "连续空行",
            "连续 ≥3 个空行（不承担版式，应删除）",
            {"default": Severity.INFO, "fixable": True},
        ),
        ("STRUCT/EMPTY-PART", "空部件", "source 文件没有任何内容块", {"default": Severity.WARN}),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- XREF：引用 ----------------
for rid, title, desc, kw in _rows(
    [
        ("XREF/UNRESOLVED", "引用目标不存在", "[@kind:id] 指向不存在的 ID", {}),
        ("XREF/UNKNOWN-KIND", "未知引用种类", "[@foo:id] 的前缀不是 profile 登记的 kind", {}),
        (
            "XREF/LITERAL-REF",
            "手写显示号",
            "正文中的 图3.1/表 2-3/式(3) 是手写显示号，重排后不会同步；建议改用 [@fig:id]",
            {"default": Severity.WARN, "layer": "profile", "fixable": False},
        ),
        ("XREF/BROKEN-LINK", "链接目标不存在", "相对链接指向的文件不存在", {}),
        ("XREF/LINK-SCHEME", "不支持的链接协议", "仅允许 http/https/mailto 与相对路径", {}),
        (
            "XREF/UNREFERENCED-FLOAT",
            "未被引用的图表公式",
            "图/表/公式从未被正文引用",
            {"default": Severity.INFO, "layer": "profile"},
        ),
        ("XREF/UNKNOWN-SUB", "子项不存在", "[@fig:id@x] 引用的子标不存在", {}),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- MATH：公式 ----------------
for rid, title, desc, kw in _rows(
    [
        (
            "MATH/TAG-NOT-ALLOWED",
            "公式内 \\tag",
            "编号由工具按稳定 ID 生成，公式体内不要写 \\tag{}",
            {"fixable": True},
        ),
        (
            "MATH/CONVERT-RESIDUE",
            "公式转换残留",
            "OMML 文本含 \\ $ _ ^ 或为空（LaTeX 未被完整转换）",
            {},
        ),
        (
            "MATH/ENV-FALLBACK",
            "公式环境回退",
            "某环境不被后端支持，已回退（对齐等可能丢失）",
            {"default": Severity.INFO},
        ),
        (
            "MATH/UNKNOWN-MACRO",
            "未登记的公式宏",
            "项目宏未在 [math.macros] 登记",
            {"layer": "project"},
        ),
        ("MATH/EMPTY", "空公式", "公式内容为空", {}),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- ASSET：资源 ----------------
for rid, title, desc, kw in _rows(
    [
        ("ASSET/MISSING", "资产文件缺失", "图片/模板文件不存在", {}),
        (
            "ASSET/LFS-POINTER",
            "LFS 指针",
            "文件内容是 Git LFS 指针而非本体；报告 asset ID、路径、类别与最小补拉命令",
            {"min_level": Severity.ERROR},
        ),
        ("ASSET/OUTSIDE-ROOT", "资产越出项目根", "图片路径解析后越出项目根目录", {}),
        ("ASSET/UNKNOWN-ID", "未知资产 ID", "引用的资源清单条目不存在", {}),
        ("ASSET/UNSUPPORTED-FORMAT", "不支持的图片格式", "仅支持 png/jpg/jpeg/svg", {}),
        (
            "ASSET/SVG-UNSAFE",
            "SVG 不安全",
            "含 <script>、事件属性、外链脚本、foreignObject、外部实体",
            {"min_level": Severity.ERROR},
        ),
        (
            "ASSET/SVG-EXTERNAL",
            "SVG 外部依赖",
            "外链 CSS/字体/图片、DOCTYPE；渲染环境可能缺失",
            {"default": Severity.WARN},
        ),
        (
            "ASSET/SVG-FONT-MISSING",
            "SVG 文字依赖未声明的字体",
            "SVG 的 <text> 用了 profile 未声明的 font-family（整条回退链都不可用）；转 PNG 后备或在别的机器上会回退成别的字体，中文可能变方块",
            {"default": Severity.WARN, "layer": "profile"},
        ),
        (
            "ASSET/LOW-RESOLUTION",
            "分辨率不足",
            "栅格图在显示尺寸下有效 DPI 低于阈值",
            {"default": Severity.WARN, "layer": "profile"},
        ),
        ("ASSET/REMOTE-URL", "远程图片", "http(s) 图片不会被拉取；资源必须在本地", {}),
        (
            "ASSET/HASH-MISMATCH",
            "资产哈希不符",
            "资源清单登记的 sha256 与文件不一致（源图被改动）",
            {},
        ),
        (
            "ASSET/MEDIA-TYPE-MISMATCH",
            "扩展名与内容不符",
            "文件魔数与扩展名不一致",
            {"default": Severity.WARN},
        ),
        (
            "ASSET/UNREGISTERED",
            "未登记的资产",
            "被引用的图片不在资源清单中（缺来源/许可/哈希）",
            {"default": Severity.WARN},
        ),
        (
            "ASSET/UNUSED",
            "未使用的资产",
            "资源清单条目未被任何部件引用",
            {"default": Severity.INFO},
        ),
        (
            "ASSET/NO-LICENSE",
            "缺许可信息",
            "资源清单条目缺 license 字段",
            {"default": Severity.WARN},
        ),
        (
            "ASSET/CONVERTER-MISSING",
            "转换器缺失",
            "SVG→PNG 需要 resvg-py（可选 extra svg）",
            {"category": "TOOL", "default": Severity.ERROR},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- BIB：参考文献 ----------------
for rid, title, desc, kw in _rows(
    [
        ("BIB/UNKNOWN-KEY", "未知文献键", "[@key] 在参考文献清单中不存在", {}),
        (
            "BIB/MISSING-FIELD",
            "著录字段缺失",
            "按文献类型必填的字段缺失",
            {"layer": "profile", "category": "NATIONAL"},
        ),
        ("BIB/BAD-YEAR", "年份格式", "year 应为四位整数", {}),
        (
            "BIB/BAD-TYPE",
            "文献类型标识",
            "type 应为 J/M/C/D/R/S/P/N/EB/DB/CP/G/A/CM/DS/PP/Z 之一",
            {"layer": "profile"},
        ),
        ("BIB/DUP-KEY", "文献键重复", "references.toml 中 key 重复", {}),
        (
            "BIB/UNUSED",
            "未被引用的文献",
            "条目未被正文引用",
            {"default": Severity.INFO, "layer": "profile"},
        ),
        (
            "BIB/ORDER-MISMATCH",
            "顺序编码与清单顺序不一致",
            "顺序编码制按首次引用编号，与清单顺序不同（仅提示）",
            {"default": Severity.INFO, "layer": "profile"},
        ),
        (
            "BIB/TOO-FEW",
            "参考文献数量不足",
            "少于 profile 要求的最少篇数",
            {"default": Severity.WARN, "layer": "project", "category": "TEMPLATE"},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- TEXT：文字规范（全部 profile/项目可覆盖） ----------------
for rid, title, desc, kw in _rows(
    [
        (
            "TEXT/QUOTE-STRAIGHT",
            "直引号",
            "中文语境应使用弯引号“”‘’",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/SPACE-ZH-EN",
            "中英文间空格",
            "中文与数字/英文之间不加空格",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/SPACE-UNIT",
            "数值与单位间距",
            "数值与字母单位之间恰好一个空格；%° 前不留空",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/PUNCT-FULLWIDTH",
            "半角标点",
            "中文语境下逗号/句号/分号/冒号应为全角（文献条目、代码、公式、URL 豁免）",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/RANGE-TILDE",
            "数值范围连接号",
            "量值范围用“～”",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/ELLIPSIS",
            "省略号",
            "中文省略号为“……”",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/DASH",
            "破折号",
            "中文破折号为“——”",
            {"fixable": True, "category": "TEAM", "layer": "profile"},
        ),
        (
            "TEXT/NUMBER-GROUPING",
            "长数字分组",
            "≥5 位整数用英文逗号每三位分组；排除年份/标准号/版本号/文件名/引用键/小数/编号",
            {"category": "TEAM", "layer": "profile", "params": {"min_digits": 5}},
        ),
        (
            "TEXT/TERM-FORBIDDEN",
            "禁用词",
            "命中项目禁用词表（词表由项目 overrides 提供；核心不预置任何具体词）",
            {"category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/TERM-CONSISTENT",
            "术语不统一",
            "同义异名应统一为首选术语",
            {"category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/ABBREV-FIRST-USE",
            "缩写首现未给全称",
            "已知缩写首次出现应在窗口内给出全称",
            {"default": Severity.WARN, "category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/PERSON",
            "人称",
            "命中项目人称词表",
            {"default": Severity.WARN, "category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/VAGUE-WORDS",
            "模糊词",
            "“可能/大概/或许/估计”等需复核",
            {"default": Severity.WARN, "category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/EMPTY-PHRASE",
            "空洞修饰",
            "“具有重要意义/效果良好/极大提升”等",
            {"default": Severity.WARN, "category": "TEAM", "layer": "project"},
        ),
        ("TEXT/PLACEHOLDER-NUMBER", "占位编号", "“图 2-X”“表 2-Y”等占位编号不应出现在成稿", {}),
        (
            "TEXT/PLACEHOLDER-TEXT",
            "占位/待补文字",
            "“待写/缺口/素材见某文件/待重新截图”等工作标记不应进入正文",
            {"category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/INTERNAL-IDENTIFIER",
            "内部标识符",
            "代码字段名/内部命名进入正文",
            {"default": Severity.WARN, "category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/HARD-WRAP",
            "中文段落硬折行",
            "一段一逻辑块，不要把全篇重折行（避免整页 diff）",
            {"default": Severity.INFO},
        ),
        (
            "TEXT/DOUBLE-SPACE",
            "连续空格",
            "正文中出现连续空格",
            {"default": Severity.WARN, "fixable": True},
        ),
        (
            "TEXT/TRAILING-SPACE",
            "行尾空格",
            "行尾有多余空格",
            {"default": Severity.WARN, "fixable": True},
        ),
        (
            "TEXT/PARA-LENGTH",
            "段落过长",
            "段落字数超过阈值",
            {"default": Severity.INFO, "category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/REVIEW-ONLY",
            "审阅意见（不判错）",
            "每句有依据/数字标来源/先整机再局部/先述趋势再解释——仅产审阅意见",
            {"default": Severity.INFO, "category": "TEAM", "layer": "project"},
        ),
        (
            "TEXT/CAPTION-SPACING",
            "题注编号间距",
            "题注编号与标题之间恰好一个空格，编号内部无空格",
            {"category": "TEMPLATE", "layer": "profile"},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- DOCX：产物级 ----------------
for rid, title, desc, kw in _rows(
    [
        (
            "DOCX/STYLE-MISSING",
            "模板缺样式",
            "profile [styles] 映射的样式在基准模板中不存在",
            {"min_level": Severity.ERROR},
        ),
        (
            "DOCX/UNMAPPED-STYLE",
            "未映射的样式",
            "文档中使用了映射表之外的段落样式",
            {"default": Severity.WARN},
        ),
        ("DOCX/EMPTY-PARA-RUN", "空段堆叠", "连续空段 ≥2，或标题/题注/公式附近有空段垫行", {}),
        ("DOCX/SOFT-RETURN", "软回车垫行", "正文段落内含 w:br 换行", {}),
        ("DOCX/OMML-COUNT", "公式数量", "m:oMath 数量与源稿公式数量不一致", {}),
        ("DOCX/TEXT-SUBSCRIPT", "文本上下标", "用 w:vertAlign 冒充上下标（应为 OMML）", {}),
        (
            "DOCX/TABLE-BORDER",
            "表格边框",
            "边框线宽不符合 profile 三线表设定",
            {"layer": "profile", "category": "TEMPLATE"},
        ),
        (
            "DOCX/TABLE-HEADER",
            "重复表头",
            "表格首行未设 tblHeader（跨页时不重复表头）；profile 的 layout.table.repeat_header = false 时不查",
            {"default": Severity.WARN, "layer": "profile", "category": "TEMPLATE"},
        ),
        (
            "DOCX/CAPTION-ADJACENCY",
            "题注相邻",
            "图题在下、表题在上且与图表相邻；同类/异类题注相邻时间距符合 profile",
            {"layer": "profile", "category": "TEMPLATE"},
        ),
        (
            "DOCX/IMAGE-EMBEDDED",
            "图片未真正嵌入",
            "图片为外链（r:link）或 SVG 缺 asvg:svgBlip/后备 PNG",
            {},
        ),
        ("DOCX/EXTERNAL-LINK", "外部关系", "除 http(s) 超链接外存在外部关系", {}),
        ("DOCX/TOC-FIELD", "目录域", "目录域缺失或未刷新（仍为占位）", {}),
        ("DOCX/PAGE-FIELD", "页码域", "页脚缺 PAGE 域", {"default": Severity.WARN}),
        (
            "DOCX/SECTION-NUMBERING",
            "页码格式",
            "节的页码格式/重启与角色设定不符",
            {"layer": "profile", "category": "TEMPLATE"},
        ),
        ("DOCX/TRACKED-CHANGES", "残留修订/批注", "交付产物含 w:ins/w:del/批注", {}),
        (
            "DOCX/EASTASIA-FONT",
            "eastAsia 字体",
            "用到的样式未显式设置 eastAsia 字体（Word 可能回退到错误字体）",
            {"default": Severity.WARN},
        ),
        (
            "DOCX/PAGE-SETUP",
            "页面设置",
            "纸张/页边距/装订线与模板规格不符",
            {"layer": "profile", "category": "TEMPLATE"},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- PDF：渲染级 ----------------
for rid, title, desc, kw in _rows(
    [
        ("PDF/BLANK-PAGE", "空白页", "无文字且无图的页", {}),
        (
            "PDF/ORPHAN-HEADING",
            "孤标题",
            "标题（产物里样式映射到 heading.N 的段落）是本页正文的最后一行，其下正文在下一页",
            {},
        ),
        ("PDF/CAPTION-SEPARATED", "题注与图表分离", "题注与对应图/表不在同页", {}),
        (
            "PDF/TABLE-SPLIT",
            "表格跨页",
            "版面级：在 PDF 里识别跨页的表格并核对续页表头。结构层面的同一条检查（首行有没有设 "
            "tblHeader）在产物级，规则 ID 是 DOCX/TABLE-HEADER",
            {"default": Severity.WARN},
        ),
        ("PDF/EQUATION-SPLIT", "公式被分页拆开", {"default": Severity.WARN}),
        ("PDF/OUT-OF-MARGIN", "内容越界", "文字/图越出版心", {}),
        ("PDF/FONT-NOT-EMBEDDED", "字体未嵌入", "PDF 中存在未嵌入字体", {}),
        (
            "PDF/FONT-UNEXPECTED",
            "字体回退",
            "PDF 实际使用字体不在期望字体集合内（缺字体回退）。期望集合 = 项目模板的字体（styles.xml "
            "的 w:rFonts 与经主题引用的西文字体）+ profile 的 layout.math.font + 本规则的 params.extra_fonts；"
            "模板读不到字体时不判。params: extra_fonts = 额外允许的字体名列表",
            {"layer": "profile", "params": {"extra_fonts": []}},
        ),
        ("PDF/PAGE-COUNT", "页数", "记录页数（不设固定页数硬指标）", {"default": Severity.INFO}),
        (
            "PDF/NOT-VERIFIED",
            "未验证",
            "PDF 级检查未执行（缺渲染后端或未要求）——诚实标注",
            {"default": Severity.WARN},
        ),
        (
            "BUILD/PDF-FAILED",
            "PDF 导出失败",
            "要求了 --pdf 但渲染后端没出 PDF（Word / LibreOffice 缺失或启动失败）；消息带后端给的原因",
            {"default": Severity.ERROR},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- REVIEW：审阅回收（阶段 5） ----------------
for rid, title, desc in [
    ("REVIEW/BASELINE-MISMATCH", "基线不符", "来稿登记的基线 ID/哈希与实际底稿不一致"),
    ("REVIEW/ANCHOR-MISSING", "锚点缺失", "来稿件落在导出映射中找不到锚点"),
    ("REVIEW/ANCHOR-SHIFTED", "锚点移位", "锚点存在但底稿文本与 A 侧不一致"),
    (
        "REVIEW/UNPARSED-REVISION",
        "无法解析的修订",
        "移动、表格结构、公式、嵌入对象等修订标为待人工",
    ),
    ("REVIEW/CONFLICT", "同段冲突", "来稿与当前稿改了同一段且文本不一致"),
    ("REVIEW/COMMENT-NOT-APPLIED", "批注未采纳", "批注意见未被应用（需记录理由）"),
    ("REVIEW/FORMAT-ONLY-REVISION", "纯格式修订", "格式修订默认不采纳但可见"),
    ("REVIEW/VERSION-UNKNOWN", "版本未知", "来稿对应的发出版本不在索引中"),
]:
    _r(rid, title, desc)

# ---------------- ENV：环境 ----------------
for rid, title, desc, kw in _rows(
    [
        (
            "ENV/MATH-BACKEND-MISSING",
            "公式后端缺失",
            "既无 Office MML2OMML.XSL 也无 pandoc；无法生成原生公式",
            {"min_level": Severity.ERROR},
        ),
        (
            "ENV/RENDER-BACKEND-MISSING",
            "渲染后端缺失",
            "要求的渲染后端（Word/LibreOffice）不可用；相关检查未执行",
            {"default": Severity.WARN},
        ),
        ("ENV/FONT-MISSING", "字体缺失", "模板/期望字体在系统中不存在", {"default": Severity.WARN}),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- 阶段 2/3 补登记：解析器、渲染器、资产链实际触发的规则 ----------------
for rid, title, desc, kw in _rows(
    [
        ("CFG/PART-SOURCE-MISSING", "部件源文件缺失", "[[parts]].source 指向的 Markdown 不存在"),
        (
            "CFG/UNKNOWN-RENDERER",
            "未知渲染器",
            "roles.<role>.renderer 不是 markdown/cover/toc/bibliography",
        ),
        (
            "MATH/NO-BACKEND",
            "公式后端缺失（文档级）",
            "无 Office MML2OMML.XSL；公式按原文输出。环境级对应规则为 ENV/MATH-BACKEND-MISSING",
            {"min_level": Severity.ERROR},
        ),
        (
            "MD/UNSUPPORTED-BLOCK",
            "不支持的块",
            "hr / 缩进代码块等被关闭的块语法；原文保留供定位",
        ),
        ("MD/INLINE-IMAGE", "行内图片", "图片必须独占一段（单图或图组），不能嵌在文字中间"),
        ("MD/UNSUPPORTED-INLINE", "不支持的行内内容", "未知行内 token；原文保留供定位"),
        ("ASSET/CONVERT-FAILED", "SVG 转换失败", "resvg 无法把 SVG 转成 PNG 后备"),
        # ADR 007：来稿回收三通道（阶段 3 DOCX 级 / 阶段 5）
        (
            "DOCX/FORMAT-DRIFT",
            "格式漂移",
            "来稿段落有效格式（行距/段前后/缩进/字体）偏离基线；默认不采纳但可见。params: kind = style-changed | direct-format | table-format",
            {"default": Severity.WARN},
        ),
        (
            "DOCX/STYLE-SWAPPED",
            "样式被换",
            "来稿把段落换成另一样式（可能是结构意图，需人工确认）",
            {"default": Severity.WARN},
        ),
        (
            "ASSET/REPLACED-IN-REVIEW",
            "来稿替换了图片",
            "word/media 里的图与 assets.toml 的 sha256 不同；候选写入 assets/ 不覆盖源图",
            {"default": Severity.INFO},
        ),
    ]
):
    _r(rid, title, desc, **kw)

# ---------------- 阶段 3 lint 补登记 ----------------
for rid, title, desc in [
    ("STRUCT/ID-MALFORMED", "ID 前缀不符", "标题/图/表/公式的 ID 应分别以 sec:/fig:/tab:/eq: 开头"),
    ("STRUCT/FIG-BAD-WIDTH", "图片宽度写法错误", "width/height 只接受 数字+单位（mm/cm/px/%）"),
    ("STRUCT/FIG-CAPTION-BOTH", "单图双重题注", "单张图同时有 alt 题注和 `: 题注` 行"),
    ("STRUCT/FIG-GROUP-WITHOUT-CAPTION", "图组无总题", "多张子图缺 `: 总题 {#fig:id}`"),
    ("STRUCT/IMAGE-IN-TABLE", "表格内放图", "单元格禁止放图片；图组用连续图片行"),
    ("STRUCT/TABLE-NO-HEADER", "表格无表头", "管道表必须有表头行与分隔行"),
    (
        "DOCX/DIRECT-FORMAT",
        "直接格式",
        "正文/标题/题注样式的 run 带直接字符格式（字号/粗斜/字体/下划线/颜色）；格式应一律经样式（ADR 004）",
    ),
]:
    _r(rid, title, desc)

# 以下规则在阶段 1–3 已由解析/编号/渲染/资产/lint 代码实际触发，状态改为 active。
# 与 tests/test_rule_registry_integrity.py 联动：新增触发的规则必须登记并在此标 active。
ACTIVE_NOW = {
    "ASSET/CONVERTER-MISSING",
    "ASSET/CONVERT-FAILED",
    "ASSET/LFS-POINTER",
    "ASSET/MISSING",
    "ASSET/OUTSIDE-ROOT",
    "ASSET/REMOTE-URL",
    "ASSET/SVG-EXTERNAL",
    "ASSET/SVG-UNSAFE",
    "ASSET/UNSUPPORTED-FORMAT",
    "BIB/BAD-TYPE",
    "BIB/DUP-KEY",
    "BIB/UNKNOWN-KEY",
    "BUILD/PDF-FAILED",
    "CFG/PART-SOURCE-MISSING",
    "CFG/UNKNOWN-RENDERER",
    "DOCX/STYLE-MISSING",
    "MATH/CONVERT-RESIDUE",
    "MATH/NO-BACKEND",
    "MATH/TAG-NOT-ALLOWED",
    "MD/INDENTED-BLOCK",
    "MD/INLINE-IMAGE",
    "MD/LEGACY-EMBED",
    "MD/RAW-HTML",
    "MD/TAB",
    "MD/UNKNOWN-EXTENSION",
    "MD/UNSUPPORTED-BLOCK",
    "MD/UNSUPPORTED-ENTITY",
    "MD/UNSUPPORTED-FOOTNOTE",
    "MD/UNSUPPORTED-HARD-BREAK",
    "MD/UNSUPPORTED-HR",
    "MD/UNSUPPORTED-INLINE",
    "MD/UNSUPPORTED-STRIKE",
    # 阶段 7：属性语法（ADR 009；md/attrs.py + lint._attr_rules，build 也报）
    "MD/ATTR-UNKNOWN-KEY",
    "MD/ATTR-BAD-VALUE",
    "MD/ATTR-UNKNOWN-VARIANT",
    "MD/ATTR-VARIANT-KIND",
    "MD/ATTR-FONT-UNKNOWN",
    "MD/ATTR-EXPLICIT",
    "MD/ATTR-SUSPECT",
    "STRUCT/DUP-ID",
    "TEXT/TRAILING-SPACE",
    "XREF/UNKNOWN-KIND",
    "XREF/UNRESOLVED",
    # 阶段 3 lint
    "MATH/EMPTY",
    "MATH/ENV-FALLBACK",
    "MD/BOM",
    "MD/CRLF",
    "MD/EMPTY-HEADING",
    "MD/FILE-NOT-IN-MANIFEST",
    "MD/HEADING-NUMBER-HANDWRITTEN",
    "MD/UNSUPPORTED-REF-IMAGE",
    "MD/UNSUPPORTED-REF-DEF",
    "STRUCT/CAPTION-DETACHED",
    "STRUCT/FIG-BAD-WIDTH",
    "STRUCT/FIG-CAPTION-BOTH",
    "STRUCT/FIG-GROUP-WITHOUT-CAPTION",
    "STRUCT/FIG-WITHOUT-CAPTION",
    "STRUCT/HEADING-DEPTH",
    "STRUCT/HEADING-SKIP",
    "STRUCT/ID-MALFORMED",
    "STRUCT/IMAGE-IN-TABLE",
    "STRUCT/TABLE-COLUMN-COUNT",
    "STRUCT/TABLE-NO-HEADER",
    "TEXT/DOUBLE-SPACE",
    "TEXT/PLACEHOLDER-TEXT",
    "TEXT/PUNCT-FULLWIDTH",
    "TEXT/QUOTE-STRAIGHT",
    "TEXT/SPACE-ZH-EN",
    "XREF/LITERAL-REF",
    # 阶段 3 verify（DOCX 级 / PDF 级）
    "DOCX/CAPTION-ADJACENCY",
    "DOCX/DIRECT-FORMAT",
    "DOCX/EASTASIA-FONT",
    "DOCX/EMPTY-PARA-RUN",
    "DOCX/EXTERNAL-LINK",
    "DOCX/IMAGE-EMBEDDED",
    "DOCX/OMML-COUNT",
    "DOCX/PAGE-FIELD",
    "DOCX/PAGE-SETUP",
    "DOCX/SECTION-NUMBERING",
    "DOCX/SOFT-RETURN",
    "DOCX/TABLE-BORDER",
    "DOCX/TABLE-HEADER",
    "DOCX/TEXT-SUBSCRIPT",
    "DOCX/TOC-FIELD",
    "DOCX/TRACKED-CHANGES",
    "DOCX/UNMAPPED-STYLE",
    "PDF/BLANK-PAGE",
    "PDF/FONT-UNEXPECTED",
    "PDF/NOT-VERIFIED",
    "PDF/ORPHAN-HEADING",
    "PDF/PAGE-COUNT",
    # 阶段 3 机械性 TEXT 规则（来源：阶段 0 E15 旧实现 clean_spaces()）
    "TEXT/CAPTION-SPACING",
    "TEXT/DASH",
    "TEXT/ELLIPSIS",
    "TEXT/HARD-WRAP",
    "TEXT/NUMBER-GROUPING",
    "TEXT/PARA-LENGTH",
    "TEXT/RANGE-TILDE",
    "TEXT/SPACE-UNIT",
    # 阶段 4：资源清单 ↔ 磁盘 ↔ Markdown 对账（src/docxmgr/assets.py）
    "ASSET/HASH-MISMATCH",
    "ASSET/LOW-RESOLUTION",
    "ASSET/MEDIA-TYPE-MISMATCH",
    "ASSET/NO-LICENSE",
    "ASSET/UNREGISTERED",
    "ASSET/UNKNOWN-ID",
    "ASSET/UNUSED",
    "ASSET/SVG-FONT-MISSING",
    # 阶段 5：review import / compare 真的会发的裁决（其余 REVIEW/* 仍 planned：本阶段不产出）
    "REVIEW/ANCHOR-MISSING",
    "REVIEW/UNPARSED-REVISION",
    "REVIEW/CONFLICT",
    "REVIEW/COMMENT-NOT-APPLIED",
    "REVIEW/FORMAT-ONLY-REVISION",
    "REVIEW/VERSION-UNKNOWN",
}
for _rid in ACTIVE_NOW:
    STATUS[_rid] = "active"


def is_active(rule_id: str) -> bool:
    return STATUS.get(rule_id) == "active"


def all_rules() -> list[RuleDef]:
    return [REGISTRY[k] for k in sorted(REGISTRY)]
