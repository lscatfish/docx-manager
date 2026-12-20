# ADR 004：DOCX 渲染——以排版基准模板为样式源，语义样式键映射

- 状态：提议（待阶段 0 模板体检结果确认细节）
- 关联：任务书 §1（模板两分）、§6

## 决策

### 模板的使用方式

1. 构建时以**只读**方式打开排版基准模板 `templates/base.docx`（python-docx `Document(path)`），不修改、不保存原文件。
2. 清空正文内容（所有段落/表格/`w:sectPr` 以外的块），**保留**：`styles.xml`、`numbering.xml`、`theme`、`fontTable`、`settings.xml`、页眉页脚部件、主题字体。
3. 所有段落/字符格式通过模板样式施加：profile `[styles]` 把语义键映射到样式名，例如：

```toml
[styles]
"body"           = "Normal"
"heading.1"      = "Heading 1"
"heading.2"      = "Heading 2"
"heading.3"      = "Heading 3"
"figure.caption" = "Figure Caption"
"table.caption"  = "Table Caption"
"table.text"     = "Table Text"
"equation"       = "Equation"
"code.block"     = "Code"
"list.bullet"    = "List Bullet"
"list.ordered"   = "List Number"
"toc.1"          = "TOC 1"
"toc.2"          = "TOC 2"
"toc.3"          = "TOC 3"
"cover.title"    = "Cover Title"
"cover.meta"     = "Cover Meta"
```

4. 构建前校验：映射到的每个样式必须存在于模板 → 否则 `DOCX/STYLE-MISSING`（error，列出缺失键与样式名）。模板里存在但未被映射的样式只在 `verify --docx` 中作为 info 列出。
5. 必要的直接格式只用于**无法由样式表达**的几何量：图片尺寸、表格列宽、表格边框线（按 profile `[layout.table]` 写入每张表的 `tblBorders`——三线表不依赖模板内置表格样式，避免跨模板漂移）、公式段制表位、分节符、页码格式。

### 节与页码

- 每个角色部件按 profile `roles.<role>.section = "new" | "continuous"` 决定是否开新节（`nextPage`）。
- 页眉页脚：所有节默认**链接到模板首节的页眉/页脚**（`headerReference` 继承）；页码格式按角色 `page_numbering = "none" | "lowerRoman" | "upperRoman" | "decimal"` 与 `restart = true/false` 写 `w:pgNumType`。
- 模板页脚若没有 PAGE 域 → `DOCX/FOOTER-NO-PAGE-FIELD`（warn）。

### 域与书签

- 目录：`TOC \o "1-{toc_depth}" \h \z \u` 域；条目由后端刷新（见 ADR 005）；无后端时域内放占位段落并在元数据里标 `toc_refreshed = false`。
- 交叉引用：在题注编号/标题编号文字上加书签 `_Ref<id>`，引用处写 `REF _Ref<id> \h` 域，域结果预填工具算好的文字 → 不刷新也显示正确，刷新后随 Word 重排同步。
- 图/表/公式编号用**普通文本**（由工具按编号表生成），不用 SEQ 域：SEQ 域在 Word 中重排依赖"更新域"，且中英文标识符与章号格式难与 profile pattern 对齐；工具是编号的唯一事实源。

### 封面

- `roles.cover.renderer = "cover"`：按 profile 的字段顺序渲染 `[meta]`（标题/副标题/作者/单位/日期/编号…），样式 `cover.*`。封面内容不来自 Markdown（也可允许 `source` 指定一个 md 文件以获得更灵活布局——v1 先做 meta 驱动）。

## 理由

- 样式全部来自模板且经映射：换模板 = 换 `templates/*.docx` + 改映射，不改代码。
- 母版只读、有 sha256 登记与版本：防止"成品反当母版"或被原地覆盖。

## 代价

- 模板必须预先具备所需样式；`docxmgr template check` 子命令帮助列出模板里"有/缺"哪些样式，并给出在 Word 中补建样式的指引。
- 不支持任意 Word 高级排版（文本框、艺术字、多栏）；这些超出"Markdown 为唯一主稿"的范围。
