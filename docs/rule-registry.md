# 规范登记表（rule registry）

> 目的：把"哪些是国标、哪些是官方模板约束、哪些只是团队偏好、哪些是旧实现兼容"分开登记，做到可审计。
> 每条规则记录：规则 ID、对象、适用层级、具体行为与单位、来源/版本与可核条款或模板段、模板例外、可自动判定程度、默认级别、正反例、测试、冲突如何决议。
> 状态：**阶段 0 草表**（来源栏的证据见 `docs/stage-0/survey-specs.md`、`survey-template.md`）。
> 机器可读的规则定义以代码为准：`uv run docxmgr rules list` / `rules describe <ID>`；本表是人读的登记簿，由 `docs/stage-0` 证据整理而来。
> 含私有工程路径与规则摘要，仅本地留档；公开发布前需脱敏。

## 0. 类别（category）与冲突决议

| 类别 | 含义 | 例子 | 冲突时 |
|---|---|---|---|
| `TEMPLATE` 官方交付模板约束 | 赛题附件 2 模板自身的样式/版心/题注样式 | 页边距、标题字体字号、题注宋体五号居中 | 交付模板是验收依据：比赛 profile 以模板为准，冲突处列出，不默默挑边 |
| `NATIONAL` 适用国标（现行版待核） | GB/T 7714、GB/T 15834、GB/T 15835、GB/T 3100… | 参考文献著录、标点、数字用法 | 记录标准号+版本+实施日期；只拿到目录/元数据时标"条款待核"，不声称实现完整国标 |
| `TEAM` 团队偏好 | 组会/负责人定的口径 | "先整机再局部"、人称、"1,000"千分位、图号点式 | 可被任何项目覆盖；不得冒充国标 |
| `LEGACY` 旧实现兼容 | 为旧稿拼法保留的迁移/映射 | `[T1]` 工作号、`![[…]]` 双括号图片、手写章节号 | 只在迁移预览/兼容模式生效，不进入通用规范默认 |
| `TOOL` 工具完整性 | 保证"不悄悄吞内容/不假绿"的保护规则 | 未知语法拒绝、LFS 指针、断链、重复 ID | **不可关闭、不可降到 info 以下** |

## 1. 自动判定程度

- `A 机械可判`：确定性规则，lint 直接给出位置与建议。
- `B 部分可判`：能查形式（字段齐全、首现位置），内容对错仍需人工。
- `C 仅人工`：事实、因果、证据充分性——工具只产审阅意见（info），AI 不得把推测变事实。

## 2. 规则登记草表

> 默认级别栏：`E` error / `W` warn / `I` info。"层"指规则默认所属：`core`（所有项目）/ `profile`（基线 profile 默认开启）/ `project`（项目特有才开启）。

### 2.1 CFG——配置与清单（TOOL）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `CFG/SCHEMA-VERSION` | 各 TOML | `schema_version` 必须存在且在支持范围 | core | A | E |
| `CFG/UNKNOWN-KEY` | 各 TOML | 未知键报错并列出相近键 | core | A | E |
| `CFG/PATH-ESCAPES-ROOT` | 所有路径字段 | 不允许 `..` 越出项目根（显式 `source_root` 除外） | core | A | E |
| `CFG/FILE-NOT-FOUND` | source/template/profile 路径 | 文件不存在 | core | A | E |
| `CFG/DUP-PART-ID` | parts[].id | 部件 ID 重复 | core | A | E |
| `CFG/UNKNOWN-ROLE` | parts[].role | 角色未在 profile.roles 定义 | core | A | E |
| `CFG/TEMPLATE-HASH-MISMATCH` | [template].sha256 | 基准模板内容与登记不符（母版被换） | core | A | E |
| `CFG/PROFILE-VERSION-UNLOCKED` | [profile].version | 未锁版本 → 提示锁定 | core | A | W |

### 2.2 MD——受限 Markdown 方言（TOOL）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 | 可 fix |
|---|---|---|---|---|---|---|
| `MD/RAW-HTML` | html_block / html_inline | 除 `<!-- -->` 外的原始 HTML 拒绝 | core | A | E | 否 |
| `MD/UNKNOWN-EXTENSION` | `:::`、独占一行的 `{…}` 等 | 未登记扩展标记 | core | A | E | 否 |
| `MD/UNSUPPORTED-FOOTNOTE` | `[^…` | 脚注不支持 | core | A | E | 否 |
| `MD/UNSUPPORTED-STRIKE` | `~~` | 删除线不支持 | core | A | E | 否 |
| `MD/UNSUPPORTED-HR` | `---`/`***` 水平线 | 不支持 | core | A | E | 否 |
| `MD/UNSUPPORTED-REF-IMAGE` | `![…][ref]` | 引用式图片不支持 | core | A | E | 否 |
| `MD/UNSUPPORTED-REF-DEF` | `[ref]: url` | 未使用的引用定义 | core | A | E | 否 |
| `MD/UNSUPPORTED-ENTITY` | `&xxx;` | HTML 实体不支持（行内代码除外） | core | A | W | 是 |
| `MD/UNSUPPORTED-HARD-BREAK` | 行尾两空格 / 反斜杠 | 硬回车不支持（不用软回车垫行） | core | A | E | 是（去尾空格） |
| `MD/HEADING-NUMBER-HANDWRITTEN` | 标题文本以编号开头 | 编号应自动生成，标题不写号 | core | A | E | 是（去编号，迁移时生成 `{#id}` 建议） |
| `MD/EMPTY-HEADING` | 空标题 | 拒绝 | core | A | E | 否 |
| `MD/INDENTED-BLOCK` | 行首 ≥4 空格 | 可能是想写代码块 | core | A | W | 否 |
| `MD/LEGACY-EMBED` | `![[path]]` | 旧拼法 → `![题注](path)` | project | A | E | 是（迁移预览） |
| `MD/FILE-NOT-IN-MANIFEST` | 未被清单引用的 .md | 提示（正文目录里的要点/过程稿应排除在源码目录外或显式忽略） | core | A | W | 否 |

### 2.3 STRUCT——结构（TOOL + profile）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `STRUCT/DUP-ID` | 所有 ID | 全项目唯一 | core | A | E |
| `STRUCT/HEADING-DEPTH` | 标题层级 | ≤ profile `heading.max_depth` | profile | A | E |
| `STRUCT/HEADING-SKIP` | 标题层级跳跃 | 不允许 1→3 | core | A | E |
| `STRUCT/PART-TITLE-MISMATCH` | H1 与清单 title | 不一致报错 | core | A | E |
| `STRUCT/FIG-WITHOUT-CAPTION` | Figure | 图必须有题注（alt 非空） | core | A | E |
| `STRUCT/CAPTION-DETACHED` | 表后 `: 题注` 与表格之间有空行 | 提示去掉空行 | core | A | W |
| `STRUCT/TABLE-COLUMN-COUNT` | 表格各行 | 列数与表头一致（markdown-it 会静默截断多出的列） | core | A | E |
| `STRUCT/LIST-DEPTH` | 列表嵌套 | ≤ profile `list.max_depth` | profile | A | E |
| `STRUCT/EQ-WITHOUT-ID` | 独立公式 | 未被引用可无 ID；被引用必须有 | core | A | W |

### 2.4 XREF——引用（TOOL）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `XREF/UNRESOLVED` | `[@kind:id]` | 目标不存在 | core | A | E |
| `XREF/UNKNOWN-KIND` | `[@foo:id]` | 前缀不是 profile 登记的 kind | core | A | E |
| `XREF/LITERAL-REF` | 正文中的 `图3.1`/`表 2-3`/`式(3)` 字面 | 手写显示号不会随重排同步 → 建议改 `[@fig:id]` | profile | B | W |
| `XREF/BROKEN-LINK` | 相对链接 | 目标文件不存在 | core | A | E |
| `XREF/LINK-SCHEME` | 链接 | 仅 http/https/mailto/相对路径 | core | A | E |
| `XREF/UNREFERENCED-FLOAT` | 图/表/公式 | 从未被正文引用 | profile | A | I |

### 2.5 MATH——公式（TOOL）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `MATH/TAG-NOT-ALLOWED` | `\tag{}`/label | 编号由工具生成 | core | A | E（可 fix） |
| `MATH/CONVERT-RESIDUE` | OMML 文本 | 含 `\ $ _ ^` 或为空 | core | A | E |
| `MATH/ENV-FALLBACK` | `aligned` 等环境 | 发生回退，对齐可能丢失 | core | A | I |
| `MATH/UNKNOWN-MACRO` | `\operatorname{wrap}` 等 | 未登记的项目宏 | project | A | E |
| `ENV/MATH-BACKEND-MISSING` | 构建 | 无 office-xsl 也无 pandoc | core | A | E |

### 2.6 ASSET——资源（TOOL）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `ASSET/MISSING` | 图片路径 | 文件不存在 | core | A | E |
| `ASSET/LFS-POINTER` | 图片/模板文件 | 内容是 LFS 指针 → 报 asset ID、路径、类别、最小补拉命令 | core | A | E |
| `ASSET/OUTSIDE-ROOT` | 图片路径 | 越出项目根 | core | A | E |
| `ASSET/UNKNOWN-ID` | `{asset=id}` | 资源清单无此 ID | core | A | E |
| `ASSET/UNSUPPORTED-FORMAT` | 扩展名 | 非 png/jpg/jpeg/svg | core | A | E |
| `ASSET/SVG-UNSAFE` | SVG | `<script>`、外链、`foreignObject`、事件属性 | core | A | E |
| `ASSET/SVG-EXTERNAL-FONT` | SVG | 依赖非系统字体/外部字体 | core | B | W |
| `ASSET/LOW-RESOLUTION` | 栅格图 | 显示尺寸下有效 DPI < profile 阈值 | profile | A | W |
| `ASSET/REMOTE-URL` | 图片 URL | http 图片不拉取 | core | A | E |
| `ASSET/HASH-MISMATCH` | 清单登记 sha256 | 源文件被改 | core | A | E |
| `ASSET/UNUSED` | 清单条目 | 未被任何部件使用 | core | A | I |
| `ASSET/NO-LICENSE` | 清单条目 | 缺许可/私有范围字段 | profile | A | W |

### 2.7 BIB——参考文献（NATIONAL + profile）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 | 来源 |
|---|---|---|---|---|---|---|
| `BIB/UNKNOWN-KEY` | `[@key]` | 清单无此条 | core | A | E | |
| `BIB/MISSING-FIELD` | 条目 | 按文献类型必填字段缺失（期刊：作者/题名/刊名/年/卷期页…） | profile | A | E | GB/T 7714 顺序编码制著录项目（版本按 profile 指定） |
| `BIB/BAD-YEAR` | year | 四位整数或含字母形式 | core | A | E | |
| `BIB/BAD-TYPE` | type | J/M/D/R/S/C/P/N/EB/… 之一 | profile | A | E | GB/T 7714 文献类型标识 |
| `BIB/DUP-KEY` | key | 重复 | core | A | E | |
| `BIB/UNUSED` | 条目 | 未被引用 | profile | A | I | |
| `BIB/UNCITED-IN-ORDER` | 顺序编码制 | 编号按首次引用顺序（工具自动重排，仅提示源清单顺序不一致） | profile | A | I | GB/T 7714 顺序编码制 |

### 2.8 TEXT——文字规范（TEAM/NATIONAL，全部 profile 可覆盖）

（待 survey-specs 回收后逐条填入来源行号；下为先列出的候选）

| 规则 ID | 对象 | 行为 | 自动 | 默认 | 类别 |
|---|---|---|---|---|---|
| `TEXT/QUOTE-STRAIGHT` | 中文语境的 `"` `'` | 用弯引号“”‘’ | A | E | TEAM（GB/T 15834 横排用弯引号） |
| `TEXT/SPACE-ZH-EN` | 中英文/数字之间 | 无空格 | A | E | TEAM |
| `TEXT/SPACE-UNIT` | 数值与单位 | 一个空格（角度°、% 除外） | A | E | 旧工具检查口径。GB/T 3101—1993 第 3.4 条规定空隙，未限定空格字符 |
| `TEXT/NUMBER-GROUPING` | ≥5 位整数 | 英文逗号每三位分组（1,000）；排除年份/标准号/版本号/文件名/引用键/小数/编号 | A | E | TEAM，仅旧版工具。Quarto 科技稿按[分节规则](standards/README.md)留空隙 |
| `TEXT/TERM-FORBIDDEN` | 词表 | 如"课题组"→"项目组" | A | E | TEAM（项目） |
| `TEXT/TERM-CONSISTENT` | 术语组 | 同义异名只保留 preferred | A | E | TEAM（项目） |
| `TEXT/ABBREV-FIRST-USE` | 缩写 | 首次出现给全称（窗口内） | B | W | TEAM |
| `TEXT/PERSON` | 人称 | 不出现"我们/笔者/课题组"等 | A | E | TEAM（项目） |
| `TEXT/PUNCT-FULLWIDTH` | 中文句内标点 | 全角，不得混用半角逗号句号 | A | E | GB/T 15834 待核 |
| `TEXT/HARD-WRAP` | 中文段落多行 | 一段一逻辑块 | A | I | TEAM |
| `TEXT/DOUBLE-SPACE` / `TEXT/TRAILING-SPACE` | 空白 | 不允许 | A | W | TEAM |
| `TEXT/ORDER-WHOLE-THEN-PART` | 叙述顺序 | 先整机再局部 | C | I | TEAM（项目，仅审阅意见） |

### 2.9 DOCX——产物级（TOOL + profile）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `DOCX/STYLE-MISSING` | 模板 | 映射的样式不存在 | core | A | E |
| `DOCX/UNMAPPED-STYLE` | 文档 | 使用了未映射的样式 | core | A | W |
| `DOCX/EMPTY-PARA-RUN` | 段落 | 连续空段 ≥2 / 标题间空段 | core | A | E |
| `DOCX/SOFT-RETURN` | `w:br` | 正文用软回车垫行 | core | A | E |
| `DOCX/OMML-COUNT` | 公式 | `m:oMath` 数 == 源稿公式数 | core | A | E |
| `DOCX/TEXT-SUBSCRIPT` | `w:vertAlign` | 文本上下标代替公式 | core | A | E |
| `DOCX/TABLE-BORDER` | 表格 | 边框线宽符合 profile 三线表 | profile | A | E |
| `DOCX/CAPTION-ADJACENCY` | 题注 | 图题在下、表题在上且与图表相邻；同类/异类题注相邻时间距符合 profile | profile | A | E |
| `DOCX/IMAGE-EMBEDDED` | 图片 | 真嵌入（无外链 r:link）；SVG 含 `asvg:svgBlip` | core | A | E |
| `DOCX/EXTERNAL-LINK` | 关系 | 除 http 超链接外无外部关系 | core | A | E |
| `DOCX/TOC-FIELD` | 目录 | 存在 TOC 域且已刷新 | core | A | E/W |
| `DOCX/PAGE-FIELD` | 页脚 | 存在 PAGE 域 | core | A | W |
| `DOCX/SECTION-NUMBERING` | 节 | 页码格式符合角色设定 | profile | A | E |
| `DOCX/TRACKED-CHANGES` | 产物 | 交付产物不含修订/批注 | core | A | E |
| `DOCX/EASTASIA-FONT` | 样式 | 用到的样式均显式设置 eastAsia 字体 | core | A | W |
| `DOCX/HEADING-SPACING` | 标题 | 段前段后符合 profile（无空段垫行） | profile | A | E |

### 2.10 PDF——渲染级（TOOL + profile）

| 规则 ID | 对象 | 行为 | 层 | 自动 | 默认 |
|---|---|---|---|---|---|
| `PDF/BLANK-PAGE` | 页 | 无文字且无图的页（分节产生的空白页） | core | A | E |
| `PDF/ORPHAN-HEADING` | 页尾 | 标题在页末而其下正文在下一页 | core | A | E |
| `PDF/CAPTION-SEPARATED` | 题注 | 题注与图/表不在同页 | core | A | E |
| `PDF/TABLE-SPLIT` | 表格 | 跨页表格无重复表头 | core | B | W |
| `PDF/EQUATION-SPLIT` | 公式 | 公式行被分页拆开 | core | B | W |
| `PDF/OUT-OF-MARGIN` | 内容 | 文字/图越出版心 | core | A | E |
| `PDF/FONT-NOT-EMBEDDED` | 字体 | 所有字体已嵌入；与 profile 期望字体集合比对（缺字体回退检测） | profile | A | E |
| `PDF/PAGE-COUNT` | 元信息 | 记录页数（不设固定页数硬指标） | core | A | I |

### 2.11 REVIEW——审阅回收（阶段 5 细化）

`REVIEW/BASELINE-MISMATCH`、`REVIEW/ANCHOR-MISSING`、`REVIEW/ANCHOR-SHIFTED`、`REVIEW/UNPARSED-REVISION`、`REVIEW/CONFLICT`、`REVIEW/COMMENT-NOT-APPLIED`、`REVIEW/FORMAT-ONLY-REVISION`、`REVIEW/VERSION-UNKNOWN`。

### 2.12 TEMPLATE——官方交付模板约束（DigitalTwin 附件 2；**只存在于项目层**，核心无任何一条内置）

> 来源：`docs/stage-0/survey-template.md`（TX#n = 模板批注文本框编号；P#n = 段落序号）与 `survey-specs.md` SPEC-001～160。下表只登记"通用机制 × 项目参数"的落点；具体数值属 DigitalTwin 试点 profile。

| 要求（短引） | 证据 | 类别 | 在 docxmgr 中的落点 |
|---|---|---|---|
| "全部页边距：左20mm，右20mm，上20mm，下20mm" | TX 批注；模板实测另有 gutter 1 cm（不一致 #1） | TEMPLATE | `template.toml [page] margin_mm/gutter_mm`；`DOCX/PAGE-SETUP` 核对 |
| 纸张 A4 | `w:pgSz w=11906 h=16838` | TEMPLATE | `[page] size = "A4"` |
| "全篇正文，宋体小四号"、"行距固定值 20 磅" | TX；P100 等 `line=400 exact` | TEMPLATE | `[styles.body]`：宋体/TNR 12 pt、固定 20 pt、两端对齐、首行 2 字符 |
| 章三号黑体居中；二级小三黑体；三级四号黑体；四级小四宋体加粗 | TX；P97–P111 | TEMPLATE | `heading.1`–`heading.4` 样式定义；旧实现里"章号后两空格"由编号 pattern `{n}  {title}` 表达 |
| 摘要约 400 汉字、关键词 3～5 个 | TX；格式:43/51 | TEMPLATE | 角色 `abstract` 的 `word_count_hint`、`keywords_range`（lint warn） |
| 目录：一级黑体小四 / 二级黑体五号 / 三级宋体五号，到三级 | TX；P61–P88 | TEMPLATE | `toc.1`–`toc.3` 样式 + `roles.toc.levels = 3` |
| "表头宋体五号，居中；Times New Roman五号；表前空一行" | TX#26/#27/#25 | TEMPLATE | `table.text` 样式；`[layout.table] space_before_pt = 20`（用段前距，不用空段） |
| "有合计时用四线表，其他情况用三线表" | TX#28 | TEMPLATE | `[layout.table] borders`：三线 1.5/0.75/1.5 pt（旧实现取值）；合计行规则 `[layout.table.total_row]`（关键字"合计"）→ 项层配置 |
| 表线 0.5 pt（模板样例）vs 1.5/0.75 pt（旧实现/团队） | 模板 §8；T:3-4；C-11 | TEMPLATE vs TEAM 冲突 | 列出不挑边：试点 profile 显式选 1.5/0.75 并注明依据（旧实现已连续多版使用） |
| "公式采用公式编辑器编辑"；编号"（3.8）"全角括号 | TX#24；P137 | TEMPLATE | OMML 原生公式（ADR 003）；`[numbering.equations] pattern = "（{ch}.{n}）"` |
| "注：插图应为矢量图"；照片 jpg/tiff 且 >1024×768 | TX#29；P146 | TEMPLATE | `[assets.svg] policy`；`ASSET/LOW-RESOLUTION` 阈值 |
| 图题在图下、表题在表上，宋体五号居中，题注内不空格 | 模板 §7；用语:181/186 | TEMPLATE | `caption_position`；`figure.caption`/`table.caption` 样式；`TEXT/CAPTION-SPACING` |
| 题注分隔符 `图4.6`（点号）vs `图4-6`（连字符，规范文档） | C-01；page_audit.py:258 | TEMPLATE（模板原件点号） | `[numbering.figures] pattern = "图{ch}.{n}"` |
| 页眉：大赛全称 + 右侧节名，下横线；页码居中；前置罗马、正文阿拉伯 | header1–8、footer3/4 | TEMPLATE | `template.toml [header]/[footer]`；`roles.*.page_numbering` |
| 参考文献 GB/T 7714—2005、顺序编码制、宋体五号、悬挂 2 字符 | TX#36；P172–P190；格式:141-142 | TEMPLATE（版本依据附件） | `citation_style = "gbt-7714-2005-numeric"`；`bibliography` 样式 |
| 整体顺序：封面→摘要→目录→各章→参考文献→心得体会→附录 | 格式:181-193 | TEMPLATE | 清单 `[[parts]]` 顺序；`心得体会` 是项目自定义角色 |
| 封面：赛事名、"第一项任务研究报告"、作品名称/参赛队员/指导教师/学校下划线、日期 | P0–P27；格式:24-33 | TEMPLATE | `roles.cover` + `[meta]` 字段；样式 `cover.*` |
| 交付：PDF 格式；2026-12-30 24 时前官网提交 | 第 6 号通知 P19/P25 | TEMPLATE（交付） | `build --pdf`（Word 后端）；`verify --require pdf:word` |

### 2.13 TEXT 规则来源对照（DigitalTwin 规范文档 → 基线 profile 默认）

| 规则 ID | 在 DigitalTwin 的出处 | 类别 | 基线 profile 是否默认开启 |
|---|---|---|---|
| `TEXT/QUOTE-STRAIGHT` | 用语:170/233（弯引号，禁直角引号） | TEAM（援引 GB/T 15834，条款未核） | 开（中文句境） |
| `TEXT/SPACE-ZH-EN` | 用语:185；build_docx.py:670-672 | TEAM（同上） | 开 |
| `TEXT/SPACE-UNIT` | 用语:185；build_docx.py:673 单位表；test_clean_spaces.py:82-86 | TEAM + GB 3100（未核） | 开；单位表来自 profile |
| `TEXT/PUNCT-FULLWIDTH` | 用语:231；参考文献条目豁免（verify_spaces.py:16,67-69） | TEAM | 开；**文献条目、行内代码、公式、URL 豁免** |
| `TEXT/RANGE-TILDE`、`TEXT/ELLIPSIS`、`TEXT/DASH` | test_clean_spaces.py:49/52 | TEAM（仅旧实现可循） | 开（可 `--fix`） |
| `TEXT/NUMBER-GROUPING` | **任务书 §4**（DigitalTwin 仅有"千位分隔统一"五字：用语:146） | TEAM（用户要求） | 开；排除范围 profile 参数 |
| `TEXT/TERM-FORBIDDEN`、`TEXT/TERM-CONSISTENT` | 用语:105-107/227/232；report_source.py:69-70 | TEAM（项目词表） | 关；由项目开启 |
| `TEXT/ABBREV-FIRST-USE` | 用语:228；report_source.py:49-68 | TEAM（项目词表） | 关；由项目开启 |
| `TEXT/PERSON` | page_audit.py:249（禁"课题组"）；基线:11（用"我们"）——口径曾反转 | TEAM（项目） | 关；由项目开启 |
| `TEXT/VAGUE-WORDS`、`TEXT/EMPTY-PHRASE`、`TEXT/GPT-TICS`、`TEXT/NOT-BUT-PATTERN` | 用语:76/86/138/156 | TEAM（项目） | 关；由项目开启，warn |
| `TEXT/PLACEHOLDER-NUMBER`（"图 2-X"） | 用语:56/60/64 | TEAM | 开（占位编号不应出现在任何成稿） |
| `TEXT/INTERNAL-IDENTIFIER`（`brush_roller` 等） | 用语:14 | TEAM（项目） | 关 |
| `TEXT/PARA-LENGTH`（段均 70～90、最长 220） | 基线:24 | TEAM | 关，info |
| `TEXT/REVIEW-ONLY`（每句有依据、数字标来源、先述趋势再解释、先整机再局部） | 用语:7/26-27/52/129；基线:15；任务书 §4 | TEAM（C 类仅人工） | info 级审阅意见，不判错 |

## 3. 冲突如何决议

1. **TOOL 类**规则保护内容完整性，任何层都不能关闭或降到 info 以下。
2. 比赛稿：`TEMPLATE`（附件 2 模板）是验收依据。`TEMPLATE` 与 `NATIONAL` 冲突时**列出不默默挑边**（例如模板引 GB/T 7714—2005，而 2025 版已发布 2026-07-01 实施：比赛 profile 写明"依据附件版本"，其他项目自选）。
3. `TEAM` 规则默认只在基线 profile 中开启或由项目开启，带"团队偏好"标注，不写成国标。
4. `LEGACY` 规则只在迁移预览中生效。

## 4. 国标/标准登记（条款待核清单）

| 标准 | 版本 | 状态 | 本项目用途 | 核到什么 | 条款 |
|---|---|---|---|---|---|
| GB/T 7714 信息与文献 参考文献著录规则 | 2005（比赛模板引用）→ 2015 → **2025**（2025-12-02 发布，**2026-07-01 实施**，代替 2015） | 2025 版自 2026-07-01 起为现行版；2005 早被 2015 代替 | 参考文献著录格式（profile 可选 `gbt-7714-2005/2015/2025-numeric`） | 标准前言"主要技术变化"清单 + 高校图书馆解读：外文作者姓氏由全大写改为首字母大写（`Einstein A`）；汉语拼音姓全大写名缩写（`LI J N`）；新增预印本 `PP`、数据集 `DS`、地图 `CM`（原"舆图"）、档案 `A`；`EB` 改为"网站、网页"；"专著"改称"图书"；"公告日期/更新日期/引用日期"改为"创建/发布或修改日期、引用日期"；非在线类型不输出引用日期；部分场合引入全角标点 | **条款待核**：未读标准正文，仅据前言与二手解读；不打包全文。来源见 `docs/stage-0/survey-standards.md` |
| GB/T 15834 标点符号用法 | 2011 | 现行（2026-12 检索未见替代版） | 弯引号、全角标点、连接号 | 目录级 + 二手转述 | **待核** |
| GB/T 15835 出版物上数字用法 | 2011 | 现行 | 数字分节、范围和换行 | [教育部所载原文](standards/README.md) | 5.1.1、5.1.3、5.1.7.2 |
| GB/T 3101 有关量、单位和符号的一般原则 | 1993 | 现行 | 科技数值分组、量值空隙 | [原文与条款索引](standards/README.md) | 3.3.1、3.4 |
| GB 3100、3102 系列 | 1993 | 待核 | 单位制及各领域量和单位 | 本轮未核 | 待核 |
| GB/T 7713.3 科技报告编写规则 | 2014（2014-05-06 发布，2014-11-01 实施） | **现行**（国家标准全文公开系统） | 科技报告结构、编排格式、字体字号表（公开 PDF 附录） | openstd 页面状态 + 清华图书馆公开 PDF 片段（范围、编排格式、字号字体表） | **部分可引** |
| GB/T 7713.1 学位论文编写规则 | 2025（2025-08-01 发布，2026-02-01 实施） | 现行 | 不适用于科技报告，仅参考 | codeofchina 元数据 | 目录级 |

> 实施前的核对来源：国家标准全文公开系统（openstd.samr.gov.cn）。未经许可不打包标准全文。
> **注意**：比赛模板明确引用 GB/T 7714—2005（见 `survey-template.md`），而现行版为 2025。比赛 profile 写明"依据附件版本（2005）"；其他项目自选版本；工具不硬编码任一版，也不擅自对比赛稿切换版本。
