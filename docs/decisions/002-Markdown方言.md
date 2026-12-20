# ADR 002：受限 Markdown 方言——markdown-it-py AST + 少量自定义规则

- 状态：已采纳（2026-12-20）；细节以 `docs/markdown-spec.md` 为唯一定义处
- 关联：任务书 §3

## 决策

### 解析器

- **markdown-it-py 4.x**（CommonMark 0.31）预设 `commonmark`，启用 `table`；挂 `mdit-py-plugins` 的 `dollarmath`（`$…$` / `$$…$$`）。
- 关闭的 CommonMark 规则（关闭后其语法会被当作普通文本，再由词法规则点名报错，**不会被悄悄吞掉**）：`lheading`（Setext 标题）、`hr`、`code`（缩进代码块）。
- 自定义规则（核心内实现，约 5 个小规则，每个 ≤60 行）：
  1. `heading_attrs`：标题行末 `{#id .class k=v}` → 标题属性（后处理标题 inline 子 token）。
  2. `math_block_attrs`：`$$ … $$ {#eq:id}`（结尾 `$$` 同行可跟属性块）→ `math_block` 携带属性。
  3. `table_caption`：表格**下一行**以 `: ` 开头 → 表题（pandoc 风格），可带 `{#tab:id}`。中间隔空行则不是题注 → 词法规则提示 `STRUCT/CAPTION-DETACHED`。
  4. `figure`：段落内**仅含一个图片**（可带属性块）→ Figure 块；alt 文本即图题。
  5. `page_break`：单独一行的 `\pagebreak` → 显式分页块。
- AST 层做结构/引用检查；**正则只查局部词法**（如直引号、`~~`、`[^`、行尾硬回车）。

### 首版支持的语法（白名单）

| 类别 | 语法 | 备注 |
|---|---|---|
| 标题 | `#`/`##`/`###`（ATX）+ 可选 `{#sec:id}` | 一文件一个 H1 = 部件标题；编号自动，**标题文字里不写编号** |
| 段落 | 一段一逻辑块，不硬回车 | 软换行按中英文相邻规则拼接 |
| 强调 | `**粗**`、`*斜*` | `~~删除线~~` 不支持 |
| 行内代码 | `` `code` `` | |
| 列表 | `-`/`*` 无序、`1.` 有序；嵌套 ≤ profile `list.max_depth` | 渲染为模板里的列表样式 |
| 表格 | 管道表，对齐 `:---:`；单元格仅行内内容；不支持合并单元格 | 列数不一致报错 |
| 图 | `![图题](assets/x.svg){#fig:id width=120mm}` | 属性：`width`/`height`（mm/cm/px/百分比）、`id`；图组用连续多个 Figure + 子图标记（v1：按行排列） |
| 表题 | 表格下一行 `: 表题 {#tab:id}` | |
| 公式 | `$…$`、`$$…$$ {#eq:id}` | `\tag` 不允许 |
| 交叉引用 | `[@fig:id]` `[@tab:id]` `[@eq:id]` `[@sec:id]` | kind 前缀由 profile `xref_kinds` 定义；未注册前缀 → 错误 |
| 文献引用 | `[@key]`、`[@k1; @k2]` | key 不含 `:`；`@key` 叙述式不支持 |
| 链接 | `[文字](http…)``、`[文字](相对路径.md)` | 相对路径必须存在；`mailto:` 允许；其他 scheme 拒绝 |
| 代码块 | 围栏 ```` ```lang ```` | 渲染为 `code.block` 样式，不染色 |
| 注释 | `<!-- … -->` | 不渲染；保留在锚点映射里供追溯 |
| 显式分页 | `\pagebreak` 单独一行 | |
| 转义 | CommonMark 反斜杠转义 | |

### 明确不支持（遇到即报错，不静默降级）

原始 HTML（除注释）、脚注 `[^1]`、引用式图片/链接定义、Setext 标题、水平线、缩进代码块、任务列表、定义列表、标题编号手写（`# 3.1 总体设计` → `MD/HEADING-NUMBER-HANDWRITTEN` 提示删除）、`\tag`、dollarmath label `$$…$$ (label)`、未转义的 `<`/`&` 造成的 html_inline（报 `MD/RAW-HTML`）、未知扩展标记（如 `:::`、`{` 独占一行、`%%`）→ `MD/UNKNOWN-EXTENSION`。

### 稳定 ID 与显示号

- ID 命名：`kind:slug`，slug 为 `[A-Za-z0-9_-]+`（ASCII），全项目唯一；重复 → `MD/DUP-ID`。
- 显示号由编号引擎生成：章 `{ch}`、节 `{ch}.{n}`、图 `图{ch}.{n}`……模式在 profile。Word 与预览共用同一张解析表（`build/*.numbers.json`）。
- 段落审阅锚点：**不写入 Markdown**；导出审阅稿时生成 `anchors.json`（锚点 = 部件 ID + 段落序号 + 文本哈希 + 源文件行范围），第一阶段侵入性为零。

### 词法规则（正则，仅局部）

直引号 `"…"`/`'…'` → `TEXT/QUOTE-STRAIGHT`；`~~` → `MD/UNSUPPORTED-STRIKE`；`[^` → `MD/UNSUPPORTED-FOOTNOTE`；行尾两个空格或反斜杠 → `MD/UNSUPPORTED-HARD-BREAK`；中文行尾软换行 → `TEXT/HARD-WRAP`（info）；行首 4 空格 → `MD/INDENTED-BLOCK`；`![…][` → `MD/UNSUPPORTED-REF-IMAGE`；`\tag{` → `MATH/TAG-NOT-ALLOWED`；`&[a-z]+;` → `MD/UNSUPPORTED-ENTITY`。

## 理由

- 现成解析器 + AST：结构判断可靠、位置信息完整（`token.map` 给行范围）。
- 白名单而非黑名单：任何未列入的构造要么被关闭规则当作文本再被词法点名，要么在 AST 校验时被拒——"未知内容不得悄悄吞掉或退为普通字串"。
- 自定义规则数量少且局部，避免自写完整解析器。

## 被否决的方案

- Pandoc 作为解析器（外部二进制硬依赖；AST 位置信息与方言不可控）。
- 正则逐行解析（旧实现做法；歧义多、不可扩展）。
- 一次实现完整 Pandoc/Pandoc-flavored Markdown（任务书明确反对）。

## 待阶段 0 勘察后补充

历史拼法兼容映射表（旧稿 → 新写法）见 `docs/stage-0/survey-outline.md` 与 `docs/authoring-guide.md` 的"迁移"节。
