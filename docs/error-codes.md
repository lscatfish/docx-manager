# 错误编号表（error-codes）

> 本表由 `uv run docxmgr rules export --format markdown` 生成规则目录部分；退出码与诊断格式为手写。
> 规则 ID 稳定可引用；`status` 列：**active** = 已有检查实现；**planned** = 已登记、将在对应阶段实现（文档里可见但当前不会触发）。
> 级别可在 profile / 项目 `[overrides.rules."AREA/NAME"]` 中调整，但不得低于"最低"列（保护类规则不可关闭）。

## 1. 进程退出码

| 码 | 常量 | 含义 | 典型场景 |
|---|---|---|---|
| 0 | OK | 通过（可能有 warn/info） | lint 无 error |
| 1 | DIAGNOSTICS | 存在 error 级诊断，或要求的验收级别未被验证 | lint/build/verify 发现问题 |
| 2 | USAGE | 命令行参数错误 | 未知子命令、缺必填参数、`init` 目标已有清单且未加 `--force` |
| 3 | CONFIG | 项目/配置无效 | 找不到 document.toml、TOML 语法错误、schema 不符、未知角色、规则级别被锁 |
| 4 | ENVIRONMENT | 环境前置条件缺失 | 无公式后端、要求的渲染后端不可用、模板文件缺失 |
| 5 | INTERNAL | 未预期内部错误 | 请用 `--debug` 重跑并提交 issue |

## 2. 诊断格式

一条诊断 = `位置 [级别] 规则ID: 实际（期望：…；建议：…）  ⟪片段⟫`

- 位置：源稿 `文件:行:列`；产物 `docx:word/document.xml#xpath`；渲染 `pdf:pageN`；配置 `文件:行`。
- `--format text`（默认）/ `json`（含 `schema_version`、`summary`、每条的 `origin` 来源层）/ `github`（Actions 注解）。
- 排序稳定（文件 → 页 → 行 → 列 → 规则），便于金样比对。

| 规则 ID | 标题 | 默认 | 最低 | 类别 | 层 | 可修复 | 状态 | 说明 |
|---|---|---|---|---|---|---|---|---|
| `ASSET/CONVERT-FAILED` | SVG 转换失败 | error | info | TOOL | core |  | active | resvg 无法把 SVG 转成 PNG 后备 |
| `ASSET/CONVERTER-MISSING` | 转换器缺失 | error | info | TOOL | core |  | active | SVG→PNG 需要 resvg-py（可选 extra svg） |
| `ASSET/HASH-MISMATCH` | 资产哈希不符 | error | info | TOOL | core |  | active | 资源清单登记的 sha256 与文件不一致（源图被改动） |
| `ASSET/LFS-POINTER` | LFS 指针 | error | error | TOOL | core |  | active | 文件内容是 Git LFS 指针而非本体；报告 asset ID、路径、类别与最小补拉命令 |
| `ASSET/LOW-RESOLUTION` | 分辨率不足 | warn | info | TOOL | profile |  | active | 栅格图在显示尺寸下有效 DPI 低于阈值 |
| `ASSET/MEDIA-TYPE-MISMATCH` | 扩展名与内容不符 | warn | info | TOOL | core |  | active | 文件魔数与扩展名不一致 |
| `ASSET/MISSING` | 资产文件缺失 | error | info | TOOL | core |  | active | 图片/模板文件不存在 |
| `ASSET/NO-LICENSE` | 缺许可信息 | warn | info | TOOL | core |  | active | 资源清单条目缺 license 字段 |
| `ASSET/OUTSIDE-ROOT` | 资产越出项目根 | error | info | TOOL | core |  | active | 图片路径解析后越出项目根目录 |
| `ASSET/REMOTE-URL` | 远程图片 | error | info | TOOL | core |  | active | http(s) 图片不会被拉取；资源必须在本地 |
| `ASSET/REPLACED-IN-REVIEW` | 来稿替换了图片 | info | info | TOOL | core |  | planned | word/media 里的图与 assets.toml 的 sha256 不同；候选写入 assets/ 不覆盖源图 |
| `ASSET/SVG-EXTERNAL` | SVG 外部依赖 | warn | info | TOOL | core |  | active | 外链 CSS/字体/图片、DOCTYPE；渲染环境可能缺失 |
| `ASSET/SVG-FONT-MISSING` | SVG 文字依赖未声明的字体 | warn | info | TOOL | profile |  | active | SVG 的 <text> 用了 profile 未声明的 font-family（整条回退链都不可用）；转 PNG 后备或在别的机器上会回退成别的字体，中文可能变方块 |
| `ASSET/SVG-UNSAFE` | SVG 不安全 | error | error | TOOL | core |  | active | 含 <script>、事件属性、外链脚本、foreignObject、外部实体 |
| `ASSET/UNKNOWN-ID` | 未知资产 ID | error | info | TOOL | core |  | active | 引用的资源清单条目不存在 |
| `ASSET/UNREGISTERED` | 未登记的资产 | warn | info | TOOL | core |  | active | 被引用的图片不在资源清单中（缺来源/许可/哈希） |
| `ASSET/UNSUPPORTED-FORMAT` | 不支持的图片格式 | error | info | TOOL | core |  | active | 仅支持 png/jpg/jpeg/svg |
| `ASSET/UNUSED` | 未使用的资产 | info | info | TOOL | core |  | active | 资源清单条目未被任何部件引用 |
| `BIB/BAD-TYPE` | 文献类型标识 | error | info | TOOL | profile |  | active | type 应为 J/M/C/D/R/S/P/N/EB/DB/CP/G/A/CM/DS/PP/Z 之一 |
| `BIB/BAD-YEAR` | 年份格式 | error | info | TOOL | core |  | planned | year 应为四位整数 |
| `BIB/DUP-KEY` | 文献键重复 | error | info | TOOL | core |  | active | references.toml 中 key 重复 |
| `BIB/MISSING-FIELD` | 著录字段缺失 | error | info | NATIONAL | profile |  | planned | 按文献类型必填的字段缺失 |
| `BIB/ORDER-MISMATCH` | 顺序编码与清单顺序不一致 | info | info | TOOL | profile |  | planned | 顺序编码制按首次引用编号，与清单顺序不同（仅提示） |
| `BIB/TOO-FEW` | 参考文献数量不足 | warn | info | TEMPLATE | project |  | planned | 少于 profile 要求的最少篇数 |
| `BIB/UNKNOWN-KEY` | 未知文献键 | error | info | TOOL | core |  | active | [@key] 在参考文献清单中不存在 |
| `BIB/UNUSED` | 未被引用的文献 | info | info | TOOL | profile |  | planned | 条目未被正文引用 |
| `BUILD/PDF-FAILED` | PDF 导出失败 | error | info | TOOL | core |  | active | 要求了 --pdf 但渲染后端没出 PDF（Word / LibreOffice 缺失或启动失败）；消息带后端给的原因 |
| `CFG/DUP-ASSET-ID` | 资产 ID 重复 | error | error | TOOL | core |  | active | assets.toml 的 id 必须唯一 |
| `CFG/DUP-PART-ID` | 部件 ID 重复 | error | error | TOOL | core |  | active | [[parts]] 的 id 必须全项目唯一 |
| `CFG/FILE-NOT-FOUND` | 文件不存在 | error | error | TOOL | core |  | active | 清单引用的 source/template/profile/资产文件不存在 |
| `CFG/PART-NO-SOURCE` | 角色缺少 source | error | error | TOOL | core |  | active | 需要 Markdown 内容的角色未给出 source |
| `CFG/PART-SOURCE-MISSING` | 部件源文件缺失 | error | info | TOOL | core |  | active | [[parts]].source 指向的 Markdown 不存在 |
| `CFG/PATH-ESCAPES-ROOT` | 路径越出项目根 | error | error | TOOL | core |  | active | 路径含 .. 或为绝对路径，越出项目根目录 |
| `CFG/PROFILE-NOT-FOUND` | profile 不存在 | error | error | TOOL | core |  | active | 内置 profile 名未登记，或 profile 路径不存在 |
| `CFG/PROFILE-VERSION` | profile 版本 | error | error | TOOL | core |  | active | 清单锁定的 profile 版本与实际不符 |
| `CFG/RULE-LEVEL-INVALID` | 级别值非法 | error | error | TOOL | core |  | active | 级别应为 error/warn/info/off |
| `CFG/RULE-LEVEL-LOCKED` | 规则级别被锁定 | error | error | TOOL | core |  | active | 请求的级别低于该规则允许的最低级别（保护类规则不可关闭或降级） |
| `CFG/RULE-UNKNOWN` | 未知规则 | error | error | TOOL | core |  | active | 覆盖了一个不存在的规则 ID |
| `CFG/SCHEMA` | 配置文件结构 | error | error | TOOL | core |  | active | TOML 结构不符合 schema：未知键、类型错误、缺必填项、schema_version 不支持 |
| `CFG/TEMPLATE-HASH-MISMATCH` | 基准模板哈希不符 | error | error | TOOL | core |  | active | 模板文件 sha256 与清单登记不一致（母版被替换或损坏） |
| `CFG/TEMPLATE-LFS-POINTER` | 基准模板是 LFS 指针 | error | error | TOOL | core |  | active | templates/ 下的 .docx 只剩 Git LFS 指针而非本体（模板没拉下来） |
| `CFG/TOML-SYNTAX` | TOML 语法 | error | error | TOOL | core |  | active | TOML 解析失败 |
| `CFG/UNKNOWN-RENDERER` | 未知渲染器 | error | info | TOOL | core |  | active | roles.<role>.renderer 不是 markdown/cover/toc/bibliography |
| `CFG/UNKNOWN-ROLE` | 未知角色 | error | error | TOOL | core |  | active | parts[].role 未在 profile.roles 或项目 roles 中定义 |
| `DOCX/CAPTION-ADJACENCY` | 题注相邻 | error | info | TEMPLATE | profile |  | active | 图题在下、表题在上且与图表相邻；同类/异类题注相邻时间距符合 profile |
| `DOCX/DIRECT-FORMAT` | 直接格式 | error | info | TOOL | core |  | active | 正文/标题/题注样式的 run 带直接字符格式（字号/粗斜/字体/下划线/颜色）；格式应一律经样式（ADR 004） |
| `DOCX/EASTASIA-FONT` | eastAsia 字体 | warn | info | TOOL | core |  | active | 用到的样式未显式设置 eastAsia 字体（Word 可能回退到错误字体） |
| `DOCX/EMPTY-PARA-RUN` | 空段堆叠 | error | info | TOOL | core |  | active | 连续空段 ≥2，或标题/题注/公式附近有空段垫行 |
| `DOCX/EXTERNAL-LINK` | 外部关系 | error | info | TOOL | core |  | active | 除 http(s) 超链接外存在外部关系 |
| `DOCX/FORMAT-DRIFT` | 格式漂移 | warn | info | TOOL | core |  | planned | 来稿段落有效格式（行距/段前后/缩进/字体）偏离基线；默认不采纳但可见。params: kind = style-changed | direct-format | table-format |
| `DOCX/IMAGE-EMBEDDED` | 图片未真正嵌入 | error | info | TOOL | core |  | active | 图片为外链（r:link）或 SVG 缺 asvg:svgBlip/后备 PNG |
| `DOCX/OMML-COUNT` | 公式数量 | error | info | TOOL | core |  | active | m:oMath 数量与源稿公式数量不一致 |
| `DOCX/PAGE-FIELD` | 页码域 | warn | info | TOOL | core |  | active | 页脚缺 PAGE 域 |
| `DOCX/PAGE-SETUP` | 页面设置 | error | info | TEMPLATE | profile |  | active | 纸张/页边距/装订线与模板规格不符 |
| `DOCX/SECTION-NUMBERING` | 页码格式 | error | info | TEMPLATE | profile |  | active | 节的页码格式/重启与角色设定不符 |
| `DOCX/SOFT-RETURN` | 软回车垫行 | error | info | TOOL | core |  | active | 正文段落内含 w:br 换行 |
| `DOCX/STYLE-MISSING` | 模板缺样式 | error | error | TOOL | core |  | active | profile [styles] 映射的样式在基准模板中不存在 |
| `DOCX/STYLE-SWAPPED` | 样式被换 | warn | info | TOOL | core |  | planned | 来稿把段落换成另一样式（可能是结构意图，需人工确认） |
| `DOCX/TABLE-BORDER` | 表格边框 | error | info | TEMPLATE | profile |  | active | 边框线宽不符合 profile 三线表设定 |
| `DOCX/TEXT-SUBSCRIPT` | 文本上下标 | error | info | TOOL | core |  | active | 用 w:vertAlign 冒充上下标（应为 OMML） |
| `DOCX/TOC-FIELD` | 目录域 | error | info | TOOL | core |  | active | 目录域缺失或未刷新（仍为占位） |
| `DOCX/TRACKED-CHANGES` | 残留修订/批注 | error | info | TOOL | core |  | active | 交付产物含 w:ins/w:del/批注 |
| `DOCX/UNMAPPED-STYLE` | 未映射的样式 | warn | info | TOOL | core |  | active | 文档中使用了映射表之外的段落样式 |
| `ENV/FONT-MISSING` | 字体缺失 | warn | info | TOOL | core |  | planned | 模板/期望字体在系统中不存在 |
| `ENV/MATH-BACKEND-MISSING` | 公式后端缺失 | error | error | TOOL | core |  | planned | 既无 Office MML2OMML.XSL 也无 pandoc；无法生成原生公式 |
| `ENV/RENDER-BACKEND-MISSING` | 渲染后端缺失 | warn | info | TOOL | core |  | planned | 要求的渲染后端（Word/LibreOffice）不可用；相关检查未执行 |
| `MATH/CONVERT-RESIDUE` | 公式转换残留 | error | info | TOOL | core |  | active | OMML 文本含 \ $ _ ^ 或为空（LaTeX 未被完整转换） |
| `MATH/EMPTY` | 空公式 | error | info | TOOL | core |  | active | 公式内容为空 |
| `MATH/ENV-FALLBACK` | 公式环境回退 | info | info | TOOL | core |  | active | 某环境不被后端支持，已回退（对齐等可能丢失） |
| `MATH/NO-BACKEND` | 公式后端缺失（文档级） | error | error | TOOL | core |  | active | 无 Office MML2OMML.XSL；公式按原文输出。环境级对应规则为 ENV/MATH-BACKEND-MISSING |
| `MATH/TAG-NOT-ALLOWED` | 公式内 \tag | error | info | TOOL | core | ✓ | active | 编号由工具按稳定 ID 生成，公式体内不要写 \tag{} |
| `MATH/UNKNOWN-MACRO` | 未登记的公式宏 | error | info | TOOL | project |  | planned | 项目宏未在 [math.macros] 登记 |
| `MD/BOM` | UTF-8 BOM | info | info | TOOL | core | ✓ | active | 文件开头有 BOM |
| `MD/CRLF` | CRLF 换行 | info | info | TOOL | core |  | active | 文件使用 CRLF 换行（建议统一 LF 并用 .gitattributes 固定） |
| `MD/EMPTY-HEADING` | 空标题 | error | info | TOOL | core |  | active | 标题文字为空 |
| `MD/FILE-NOT-IN-MANIFEST` | 未入清单的源文件 | warn | info | TOOL | core |  | active | 项目里的 .md 没有被任何 [[parts]] 引用（写作要点/过程稿不应放在源码目录或应显式忽略） |
| `MD/HEADING-NUMBER-HANDWRITTEN` | 标题手写编号 | error | info | TOOL | core | ✓ | active | 标题文字以编号开头（如 # 3.1 总体设计）；显示号由工具自动生成 |
| `MD/INDENTED-BLOCK` | 行首缩进 | warn | info | TOOL | core |  | active | 行首 ≥4 空格（可能是想写代码块） |
| `MD/INLINE-IMAGE` | 行内图片 | error | info | TOOL | core |  | active | 图片必须独占一段（单图或图组），不能嵌在文字中间 |
| `MD/LEGACY-EMBED` | 旧式双括号图片 | error | info | LEGACY | project |  | active | ![[path]] 为旧拼法，应写 ![题注](path) |
| `MD/RAW-HTML` | 原始 HTML | error | info | TOOL | core |  | active | 除 <!-- 注释 --> 外的原始 HTML 不支持 |
| `MD/SETEXT-HEADING` | Setext 标题 | error | info | TOOL | core |  | planned | 下划线式标题不支持，请用 ATX（#） |
| `MD/TAB` | 制表符 | warn | info | TOOL | core | ✓ | active | 源稿中使用制表符（用空格） |
| `MD/UNKNOWN-EXTENSION` | 未知扩展标记 | error | info | TOOL | core |  | active | :::、独占一行的 {…} 等未登记扩展 |
| `MD/UNSUPPORTED-BLOCK` | 不支持的块 | error | info | TOOL | core |  | active | hr / 缩进代码块等被关闭的块语法；原文保留供定位 |
| `MD/UNSUPPORTED-ENTITY` | HTML 实体 | warn | info | TOOL | core | ✓ | active | &xxx; 实体不支持（行内代码除外） |
| `MD/UNSUPPORTED-FOOTNOTE` | 脚注不支持 | error | info | TOOL | core |  | active | [^…] 语法不支持 |
| `MD/UNSUPPORTED-HARD-BREAK` | 硬回车 | error | info | TOOL | core | ✓ | active | 行尾两空格或反斜杠的硬换行不支持（不用软回车垫行） |
| `MD/UNSUPPORTED-HR` | 水平线不支持 | error | info | TOOL | core |  | active | --- / *** 水平线不支持 |
| `MD/UNSUPPORTED-INLINE` | 不支持的行内内容 | error | info | TOOL | core |  | active | 未知行内 token；原文保留供定位 |
| `MD/UNSUPPORTED-REF-DEF` | 引用定义不支持 | error | info | TOOL | core |  | active | [ref]: url 语法不支持 |
| `MD/UNSUPPORTED-REF-IMAGE` | 引用式图片不支持 | error | info | TOOL | core |  | active | ![…][ref] 语法不支持 |
| `MD/UNSUPPORTED-STRIKE` | 删除线不支持 | error | info | TOOL | core |  | active | ~~ 语法不支持 |
| `PDF/BLANK-PAGE` | 空白页 | error | info | TOOL | core |  | active | 无文字且无图的页 |
| `PDF/CAPTION-SEPARATED` | 题注与图表分离 | error | info | TOOL | core |  | planned | 题注与对应图/表不在同页 |
| `PDF/EQUATION-SPLIT` | 公式被分页拆开 | error | info | TOOL | core |  | planned | {'default': <Severity.WARN: 'warn'>} |
| `PDF/FONT-NOT-EMBEDDED` | 字体未嵌入 | error | info | TOOL | core |  | planned | PDF 中存在未嵌入字体 |
| `PDF/FONT-UNEXPECTED` | 字体回退 | error | info | TOOL | profile |  | active | PDF 实际使用字体不在期望字体集合内（缺字体回退） |
| `PDF/NOT-VERIFIED` | 未验证 | warn | info | TOOL | core |  | active | PDF 级检查未执行（缺渲染后端或未要求）——诚实标注 |
| `PDF/ORPHAN-HEADING` | 孤标题 | error | info | TOOL | core |  | active | 标题在页末而其下正文在下一页 |
| `PDF/OUT-OF-MARGIN` | 内容越界 | error | info | TOOL | core |  | planned | 文字/图越出版心 |
| `PDF/PAGE-COUNT` | 页数 | info | info | TOOL | core |  | active | 记录页数（不设固定页数硬指标） |
| `PDF/TABLE-SPLIT` | 表格跨页 | warn | info | TOOL | core |  | active | 跨页表格缺重复表头 |
| `REVIEW/ANCHOR-MISSING` | 锚点缺失 | error | info | TOOL | core |  | active | 来稿件落在导出映射中找不到锚点 |
| `REVIEW/ANCHOR-SHIFTED` | 锚点移位 | error | info | TOOL | core |  | planned | 锚点存在但底稿文本与 A 侧不一致 |
| `REVIEW/BASELINE-MISMATCH` | 基线不符 | error | info | TOOL | core |  | planned | 来稿登记的基线 ID/哈希与实际底稿不一致 |
| `REVIEW/COMMENT-NOT-APPLIED` | 批注未采纳 | error | info | TOOL | core |  | active | 批注意见未被应用（需记录理由） |
| `REVIEW/CONFLICT` | 同段冲突 | error | info | TOOL | core |  | active | 来稿与当前稿改了同一段且文本不一致 |
| `REVIEW/FORMAT-ONLY-REVISION` | 纯格式修订 | error | info | TOOL | core |  | active | 格式修订默认不采纳但可见 |
| `REVIEW/UNPARSED-REVISION` | 无法解析的修订 | error | info | TOOL | core |  | active | 移动、表格结构、公式、嵌入对象等修订标为待人工 |
| `REVIEW/VERSION-UNKNOWN` | 版本未知 | error | info | TOOL | core |  | active | 来稿对应的发出版本不在索引中 |
| `STRUCT/CAPTION-DETACHED` | 题注与表格分离 | warn | info | TOOL | core |  | active | 表格后的 ': 题注' 与表格之间有空行，将不被识别为题注 |
| `STRUCT/CONSECUTIVE-BLANK-LINES` | 连续空行 | info | info | TOOL | core | ✓ | planned | 连续 ≥3 个空行（不承担版式，应删除） |
| `STRUCT/DUP-ID` | ID 重复 | error | error | TOOL | core |  | active | 章/节/图/表/公式 ID 全项目唯一 |
| `STRUCT/EMPTY-PART` | 空部件 | warn | info | TOOL | core |  | planned | source 文件没有任何内容块 |
| `STRUCT/EQ-WITHOUT-ID` | 公式缺少 ID | warn | info | TOOL | core |  | planned | 被引用的独立公式必须有 {#eq:id} |
| `STRUCT/FIG-BAD-WIDTH` | 图片宽度写法错误 | error | info | TOOL | core |  | active | width/height 只接受 数字+单位（mm/cm/px/%） |
| `STRUCT/FIG-CAPTION-BOTH` | 单图双重题注 | error | info | TOOL | core |  | active | 单张图同时有 alt 题注和 `: 题注` 行 |
| `STRUCT/FIG-GROUP-WITHOUT-CAPTION` | 图组无总题 | error | info | TOOL | core |  | active | 多张子图缺 `: 总题 {#fig:id}` |
| `STRUCT/FIG-WITHOUT-CAPTION` | 图缺少题注 | error | info | TOOL | core |  | active | 图片的 alt 文本（题注）为空 |
| `STRUCT/HEADING-DEPTH` | 标题层级过深 | error | info | TOOL | profile |  | active | 标题层级超过 profile heading.max_depth |
| `STRUCT/HEADING-SKIP` | 标题层级跳跃 | error | info | TOOL | core |  | active | 不允许从一级直接跳到三级 |
| `STRUCT/ID-MALFORMED` | ID 前缀不符 | error | info | TOOL | core |  | active | 标题/图/表/公式的 ID 应分别以 sec:/fig:/tab:/eq: 开头 |
| `STRUCT/IMAGE-IN-TABLE` | 表格内放图 | error | info | TOOL | core |  | active | 单元格禁止放图片；图组用连续图片行 |
| `STRUCT/LIST-DEPTH` | 列表嵌套过深 | error | info | TOOL | profile |  | planned | 列表嵌套层级超过 profile list.max_depth |
| `STRUCT/PART-TITLE-MISMATCH` | 部件标题不符 | error | info | TOOL | core |  | planned | 文件 H1 与清单 title 不一致 |
| `STRUCT/TABLE-COLUMN-COUNT` | 表格列数不一致 | error | info | TOOL | core |  | active | 某行列数与表头不一致（解析器会静默截断多出的列） |
| `STRUCT/TABLE-NO-HEADER` | 表格无表头 | error | info | TOOL | core |  | active | 管道表必须有表头行与分隔行 |
| `TEXT/ABBREV-FIRST-USE` | 缩写首现未给全称 | warn | info | TEAM | project |  | planned | 已知缩写首次出现应在窗口内给出全称 |
| `TEXT/CAPTION-SPACING` | 题注编号间距 | error | info | TEMPLATE | profile |  | active | 题注编号与标题之间恰好一个空格，编号内部无空格 |
| `TEXT/DASH` | 破折号 | error | info | TEAM | profile | ✓ | active | 中文破折号为“——” |
| `TEXT/DOUBLE-SPACE` | 连续空格 | warn | info | TOOL | core | ✓ | active | 正文中出现连续空格 |
| `TEXT/ELLIPSIS` | 省略号 | error | info | TEAM | profile | ✓ | active | 中文省略号为“……” |
| `TEXT/EMPTY-PHRASE` | 空洞修饰 | warn | info | TEAM | project |  | planned | “具有重要意义/效果良好/极大提升”等 |
| `TEXT/HARD-WRAP` | 中文段落硬折行 | info | info | TOOL | core |  | active | 一段一逻辑块，不要把全篇重折行（避免整页 diff） |
| `TEXT/INTERNAL-IDENTIFIER` | 内部标识符 | warn | info | TEAM | project |  | planned | 代码字段名/内部命名进入正文 |
| `TEXT/NUMBER-GROUPING` | 长数字分组 | error | info | TEAM | profile |  | active | ≥5 位整数用英文逗号每三位分组；排除年份/标准号/版本号/文件名/引用键/小数/编号 |
| `TEXT/PARA-LENGTH` | 段落过长 | info | info | TEAM | project |  | active | 段落字数超过阈值 |
| `TEXT/PERSON` | 人称 | warn | info | TEAM | project |  | planned | 命中项目人称词表 |
| `TEXT/PLACEHOLDER-NUMBER` | 占位编号 | error | info | TOOL | core |  | planned | “图 2-X”“表 2-Y”等占位编号不应出现在成稿 |
| `TEXT/PLACEHOLDER-TEXT` | 占位/待补文字 | error | info | TEAM | project |  | active | “待写/缺口/素材见某文件/待重新截图”等工作标记不应进入正文 |
| `TEXT/PUNCT-FULLWIDTH` | 半角标点 | error | info | TEAM | profile | ✓ | active | 中文语境下逗号/句号/分号/冒号应为全角（文献条目、代码、公式、URL 豁免） |
| `TEXT/QUOTE-STRAIGHT` | 直引号 | error | info | TEAM | profile | ✓ | active | 中文语境应使用弯引号“”‘’ |
| `TEXT/RANGE-TILDE` | 数值范围连接号 | error | info | TEAM | profile | ✓ | active | 量值范围用“～” |
| `TEXT/REVIEW-ONLY` | 审阅意见（不判错） | info | info | TEAM | project |  | planned | 每句有依据/数字标来源/先整机再局部/先述趋势再解释——仅产审阅意见 |
| `TEXT/SPACE-UNIT` | 数值与单位间距 | error | info | TEAM | profile | ✓ | active | 数值与字母单位之间恰好一个空格；%° 前不留空 |
| `TEXT/SPACE-ZH-EN` | 中英文间空格 | error | info | TEAM | profile | ✓ | active | 中文与数字/英文之间不加空格 |
| `TEXT/TERM-CONSISTENT` | 术语不统一 | error | info | TEAM | project |  | planned | 同义异名应统一为首选术语 |
| `TEXT/TERM-FORBIDDEN` | 禁用词 | error | info | TEAM | project |  | planned | 命中项目禁用词表（词表由项目 overrides 提供；核心不预置任何具体词） |
| `TEXT/TRAILING-SPACE` | 行尾空格 | warn | info | TOOL | core | ✓ | active | 行尾有多余空格 |
| `TEXT/VAGUE-WORDS` | 模糊词 | warn | info | TEAM | project |  | planned | “可能/大概/或许/估计”等需复核 |
| `XREF/BROKEN-LINK` | 链接目标不存在 | error | info | TOOL | core |  | planned | 相对链接指向的文件不存在 |
| `XREF/LINK-SCHEME` | 不支持的链接协议 | error | info | TOOL | core |  | planned | 仅允许 http/https/mailto 与相对路径 |
| `XREF/LITERAL-REF` | 手写显示号 | warn | info | TOOL | profile |  | active | 正文中的 图3.1/表 2-3/式(3) 是手写显示号，重排后不会同步；建议改用 [@fig:id] |
| `XREF/UNKNOWN-KIND` | 未知引用种类 | error | info | TOOL | core |  | active | [@foo:id] 的前缀不是 profile 登记的 kind |
| `XREF/UNKNOWN-SUB` | 子项不存在 | error | info | TOOL | core |  | planned | [@fig:id@x] 引用的子标不存在 |
| `XREF/UNREFERENCED-FLOAT` | 未被引用的图表公式 | info | info | TOOL | profile |  | planned | 图/表/公式从未被正文引用 |
| `XREF/UNRESOLVED` | 引用目标不存在 | error | info | TOOL | core |  | active | [@kind:id] 指向不存在的 ID |
