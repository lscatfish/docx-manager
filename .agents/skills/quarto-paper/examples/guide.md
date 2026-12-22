# 从一个能跑的例子开始

在准备写稿的工作目录执行，使用 Python 3.11+ 和 Quarto CLI。下面假定 Skill 放在 `.agents/skills/quarto-paper`，安装在其他位置时只替换这段路径。每个示例从同一个工作目录独立开始。目录已经存在就换新名字。无需编辑 Skill 本身。

## 单篇论文

```sh
python .agents/skills/quarto-paper/scripts/start.py paper demo-paper
cd demo-paper
quarto render paper.qmd --to docx --no-execute
```

paper.docx 是中间稿。按下方流程生成排版稿后再与样张比较。先找“计算公式”和“转速响应”，检查公式编号、图题和后文引用。[源稿](../templates/writing/paper.qmd) 中的模板路径在创建时会调整为本地 reference.docx。[对照图片](../templates/format/README.md) 展示了段落、字符和公式样式。

**练习**　把图题改成“给定转速变化后的响应”，保留 `#fig-response`，重新构建。正文中的 `@fig-response` 应仍指向该图。实际项目中还要根据事实改正文、坐标、图源和结论。

## 多人分章

```sh
python .agents/skills/quarto-paper/scripts/start.py book demo-book
cd demo-book
quarto render --no-execute
```

检查 _book 下的 DOCX 和 index.html。顺着 [方法章](../templates/writing/book/method.qmd) 和 [结果章](../templates/writing/book/results.qmd) 核对公式、表格和章节链接。文献由 [sources.bib](../templates/writing/book/sources.bib) 提供。

**练习**　甲在 method.qmd 添加新的记录行，乙在 results.qmd 引用 `@tbl-record`。合并后在项目根构建整本。只渲染 results.qmd 无法验证前一章的目标。增加章节时同时修改 `_quarto.yml`。引用键按内容命名，避免用章节序号做键。

## SVG 流程图

[查看 Word 中的图形、题注与页码](../templates/format/preview/word-flow.png)

只想查看示例时，在 VS Code 中打开 [flow.qmd](flow.qmd)，点 Quarto 的「预览」，再用桌面 Word 打开生成的 `flow.docx`。仓库内的示例通过相对路径使用 Skill 自带的 [Word 模板](../templates/format/reference.docx)。正文和 SVG 原图不用移动。

需要一份可以单独搬走的示例时，运行以下命令。脚本会复制模板，并将新稿的 `reference-doc` 改为同目录的 `reference.docx`。

```sh
python .agents/skills/quarto-paper/scripts/start.py svg demo-svg
cd demo-svg
quarto render flow.qmd --to docx --no-execute
```

[源稿](flow.qmd) 配套 [原图](flow.svg)。核对三个框、两条箭头、图题和下文引用。width 控制纸面尺寸。Quarto 构建时自动加载 [空格过滤器](../scripts/spaces.lua)，不需要 Python 环境。题注和正文引用应显示为“图1”，编号前没有空格；需要间隔的量值使用普通空格。移动源稿时也要带上过滤器，并核对 `filters` 路径。若提示缺少 rsvg-convert，核对 DOCX 中是否保留 SVG、目标阅读器能否显示。记录兼容风险，不另存位图替换原图。

## 生成和对照图相同的普通稿

从最初的工作目录执行。以下命令使用桌面 Word 导出 PDF。没有桌面 Word 时去掉 `--word`，仍可生成排版后的 DOCX。

```sh
uv run .agents/skills/quarto-paper/scripts/word_report.py demo-book/_book/测量方法与复核.docx demo-book/排版稿.docx --layout-only --word
```

检查第3页的表1-1、表1-2，前者三条线，后者四条线。第4页的“式（1.1）”和“表1-2”均为黑色，点击后回到第3页。

## 生成带分节的交付稿

以单篇为例，回到最初的工作目录。Windows 桌面 Word 和 uv 可用时执行下面一行，输出需使用新文件名。

```sh
uv run .agents/skills/quarto-paper/scripts/word_report.py demo-paper/paper.docx demo-paper/final.docx --header "转速响应试验" --word
```

打开 final.docx 和 final.pdf。封面无页码，摘要为 I，目录为 II，正文从 1 起。对照 [交付条件](../edit.md#word-交付)。没有桌面 Word 时可省略 `--word`，此时只生成待更新域的 DOCX。

## 一次真实任务应该怎样交接

给 AI 的请求示例

> 只改结果章。把方法章中同一工况的两次读数列出来并计算均值，引用原表。不要改公式键。给我修改文件、成稿和未验证事项。

预期处理方式

1. 打开目标表，确认它是否真的有两次读数。示例中的表仅有记录类型和示意曲线，两次读数写在结果段。不能说读数来自该表。
2. 保留“12 mm 和 14 mm 的算术平均值为13 mm”，把表引用放在说明曲线用途的句子旁。若要求从表取数，明确指出缺少对应数据表。
3. 构建整本，检查链接与数值，报告实际核查过的输出。
