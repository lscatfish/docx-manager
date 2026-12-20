# ADR 004：DOCX 渲染——以"样式完备的排版基准模板"为样式源，语义样式键映射

- 状态：已采纳（2026-12-20；同日依阶段 0 模板体检结果修订，见"修订记录"）
- 关联：任务书 §1（模板两分）、§6

## 背景（阶段 0 实测）

官方模板（DigitalTwin 附件 2）**不是可用的样式模板**：257 段中 244 段是 Normal + 直接格式；只有 18 个样式（标题 1–3 的定义与实际标题格式完全不符、未被使用）；**没有** Caption、TOC 1–3、heading 4、表格样式、公式段落样式；目录是手敲 28 条、无 TOC 域；4 个页脚页码是硬编码文字；公式是 14 个 OLE（Equation 3.0，已停用）。真正的规范要求写在 45 个楷体批注文本框里（页边距 20 mm、表头宋体五号居中、有合计用四线表否则三线表……）。见 `docs/stage-0/survey-template.md` §3.4、§6–§9、§13。

旧实现的做法是打开它后用直接格式覆盖一切（B:995-1050），这正是"样式漂移"的来源之一。

## 决策

### 1. 排版基准模板必须是"样式完备"的 .docx

构建只从模板取：`styles.xml`（命名样式）、`numbering.xml`、主题字体、页面设置（纸张/页边距/页眉页脚距离）、页眉页脚部件。**正文内容、直接格式、文本框、OLE 一律不取**。

### 2. 模板由声明式样式规格生成（`docxmgr template build`）

- 输入 `template.toml`（随 profile 或项目，**纯文本可版本化**）：页面设置、默认字体字号、每个语义样式的完整定义（字体 eastAsia/ascii/hAnsi、字号、加粗、对齐、段前段后、行距、缩进、大纲级别、keepNext/keepLines、编号定义、页眉页脚内容含域）。
- 输出 `.docx`（python-docx 从空白文档生成，逐样式写入 `w:style`）。合成模板与项目适配模板都走这条路 → 模板可复现、可 diff、可审计。
- 生成的 .docx 登记在清单 `[template]`：`path`、`sha256`、`spec`（来源规格文件）、可选 `derived_from`（被测量的参考文档路径 + sha256 + 测量日期）。

### 3. 从参考文档提取规格（`docxmgr template measure`）

- 输入任意 .docx（如官方附件），输出每段的**有效格式**（直接格式 → 样式链 → docDefaults）与样式表、节设置、页眉页脚域清单，并给出一份可编辑的 `template.toml` 草稿。
- 人（或 AI）把草稿与文档里的规范性文字（批注/说明）对照后定稿 → `template build` → 项目适配模板。这一步是"另存项目适配模板并记录差异"的实现方式；**母版原件只读不动，也不被当成母版**。
- 旧 README 的规矩"改排版先量模板"由此成为工具能力，而不是手工 python 片段。

### 4. 语义样式键映射（profile `[styles]`）

```toml
[styles]
"body"           = "Body Text"        # 名称必须存在于模板
"heading.1"      = "Heading 1"
"heading.2"      = "Heading 2"
"heading.3"      = "Heading 3"
"heading.4"      = "Heading 4"
"figure.caption" = "Figure Caption"
"table.caption"  = "Table Caption"
"table.text"     = "Table Text"
"equation"       = "Equation"
"code.block"     = "Code Block"
"list.bullet"    = "List Bullet"
"list.ordered"   = "List Number"
"quote"          = "Quote"
"toc.1"          = "TOC 1"
"toc.2"          = "TOC 2"
"toc.3"          = "TOC 3"
"bibliography"   = "Bibliography"
"cover.title"    = "Cover Title"
...
```

- 构建前校验每个映射的样式存在 → 否则 `CFG/STYLE-MISSING`（error）。模板里有而映射未用的样式只在 `verify --docx` 以 info 列出。
- 段落/字符格式**一律经样式**施加；直接格式只用于几何量：图片尺寸、表格列宽、三线表边框（按 profile `[layout.table]` 写入每张表）、公式段制表位、分节符与页码格式。

### 5. 节、页码、页眉页脚

- 角色决定开节（`roles.<role>.section = "new" | "continuous"`）与页码（`none | lowerRoman | upperRoman | decimal`，`restart`）。
- 页眉页脚内容来自**模板的页眉页脚部件**（规格里声明：左文字/右文字 + PAGE 域等）；右侧"本节名称"用 `STYLEREF` 域引用标题样式，或由工具在每节写入（profile 选择 `header.title_source = "styleref" | "static"`）。
- 模板页脚无 PAGE 域 → `DOCX/FOOTER-NO-PAGE-FIELD`（warn）。

### 6. 域与书签

- 目录：`TOC \o "1-{depth}" \h \z \u` 域，条目由后端刷新；无后端时域内放提示段并在 build.json 标 `toc_refreshed = false`。
- 交叉引用：编号文字上加书签 `_Ref<id>`，引用处写 `REF _Ref<id> \h` 域，域结果预填工具算好的文字。
- 图/表/公式编号用普通文本（工具是编号唯一事实源），不用 SEQ 域。

## 修订记录

- 2026-12-20 初版：直接以官方模板为样式源。
- 2026-12-20 修订：实测证明官方模板无可用样式 → 改为"声明式规格 → 生成样式完备模板；参考文档只用于测量"。新增 `template build` / `template measure` 两个通用能力。

## 被否决的方案

- 打开官方模板后用直接格式覆盖（旧实现；样式漂移、依赖母版内容结构、封面段落序号硬编码）。
- 把官方附件 2 原样当作基准模板（无 Caption/TOC/公式样式；直接格式占 95%）。
- 手工在 Word 里另存并补样式（不可复现、无法 diff、易带入母版残留内容）。
