# Word 样式与渲染对照

需要分节页码时，参照 [Word 交付命令](../../edit.md#word-交付)。以下三张来自桌面 Word，使用同一份 paper.qmd。

| 摘要 | 自动目录 | 章节页眉、题注与引用 |
|---|---|---|
| ![摘要](preview/word-report-2.png) | ![目录](preview/word-report-3.png) | ![正文](preview/word-report-5.png) |

## 基础模板

[下载 reference.docx](reference.docx) · [单篇源稿](../writing/paper.qmd) · [多章源稿](../writing/book/README.md) · [编辑规约](../../edit.md)

基础样图来自 Quarto 中间稿，用 [word_report.py](../../scripts/word_report.py) 的 `--layout-only --word` 生成排版稿并由桌面 Word 导出 PDF 后逐页渲染。页面是 A4，四边20 mm，装订线10 mm。中文字体按下表，西文默认 Times New Roman。字体和分页以指定交付环境为准。

| 用途 | 样式 | 字体与行距 |
|---|---|---|
| 正文 | Body Text、First Paragraph | 宋体12 pt，首行24 pt，最小20 pt |
| 封面副标题 | Subtitle | 黑体14 pt，西文Times New Roman |
| 行内命令、文件名和字段名 | Verbatim Char | 继承所在段落的字体与字号 |
| 独立代码块 | Source Code | 西文Consolas，中文宋体，11 pt |
| 一级、二级、三级标题 | Heading 1、2、3 | 黑体16、15、14 pt，一级另起一页 |
| 纯文字定行距 | FixedBody | 宋体12 pt，固定20 pt，首行24 pt |
| 说明段 | NoteText | 楷体10.5 pt，固定18 pt，段前6 pt、段后9 pt |
| 紧凑段 | Dense | 宋体10.5 pt，固定16 pt，段前后各3 pt |
| 居中封面行 | CoverLine | 黑体14 pt，固定28 pt |
| 术语、参数 | Term、Value | 黑体与 Arial，分别12、14 pt，加粗 |
| 表内文字与图片 | Compact | 宋体10.5 pt，最小16 pt，允许图片撑开 |

## 1　标题、摘要和关键词

正文第一段写目的、方法、结果、范围。用 CoverLine 居中，保留摘要中的单位与试验条件。

![标题、摘要、关键词和说明](preview/page-1.png)

## 2　段落、字符和公式

```markdown
::: {custom-style="FixedBody"}
以最后一秒的平均转速作为[稳态转速]{custom-style="Term"}。
:::

将目标转速设为[1 500 r/min]{custom-style="Value"}。

$$
\bar n=\frac{1}{N}\sum_{i=1}^{N}n_i
$$ {#eq-mean}

按[@eq-mean]计算平均值。
```

固定行距只给纯文字段。高分式、图片、表内图需要能撑开的行距。对照粗体的中西文、公式上下标及说明段的间距。

![三级标题、混排、两种段落、公式](preview/page-2.png)

## 3　插图、表格和引用

```markdown
![转速阶跃响应示意](response.png){#fig-response width=115mm}

| 组别 | 偏差 |
|:-----|-----:|
| A    | −1%  |

: 稳态偏差 {#tbl-error}

结果见[@fig-response]和[@tbl-error]。
```

图题在下，表题在上。对照图像上下边界是否可见、表头单位是否清楚。图源为仓库合成素材的原字节副本。

![图片、题注、数字对齐与表格](preview/page-3.png)

## 4　结论、列表、脚注和链接

```markdown
数据仅演示排版。[^scope]

[^scope]: 正式报告须注明来源。

返回[试验方法](#sec-method)。
```

![结论、脚注与链接](preview/page-4.png)

## 5　多章图表和文献

第3页同时展示无合计的三线表和有合计的四线表。顶底线1.5磅，其余横线0.75磅，表题居中。第4页的章节、公式和表号均可点击，文字黑色。

按顺序对照 [method.qmd](../writing/book/method.qmd)、[results.qmd](../writing/book/results.qmd) 和 [sources.bib](../writing/book/sources.bib)。确认式号和表号跨章后仍指向第一章。手册示例没有出版年份，故默认引文显示“不详”。

![表内插图、编号和引用](preview/book-sample-3.png)
![跨章引用](preview/book-sample-4.png)
![参考文献](preview/book-sample-5.png)
