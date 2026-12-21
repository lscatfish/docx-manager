# 论文编辑规约

适用于本库的 Quarto 稿。参与者与 AI 使用同一份 UTF-8 的 .qmd 主稿。旧 docxmgr 示例沿用其原有方言，禁止把两套语法混进同一份稿。

## 先选一条路径

先在浏览器打开[七组源码与成品对照](templates/format/gallery.html)。左侧可直接复制，右侧查看实际排版。改模板后须同时重新渲染、更新 PNG 和 HTML 中的源稿片段。

| 我需要 | 复制哪份 | 对照 |
|---|---|---|
| 单篇论文、字体、行距、公式、插图 | [paper.qmd](templates/writing/paper.qmd) 和同目录 response.png，保留相邻的 format/reference.docx | [第 1 至 4 页](templates/format/README.md) |
| 团队分章、文献、表内图、跨章引用 | [多章工程说明](templates/writing/book/README.md) | [方法页](templates/format/preview/book-sample-3.png)、[跨章页](templates/format/preview/book-sample-4.png)、[文献页](templates/format/preview/book-sample-5.png) |
| 只改文字 | 读[语言模板](templates/language/README.md)和上下文 | 对照证据、术语、单位、统计口径 |

## 写作顺序

数字、量和单位先核对[国标原文与条款索引](docs/standards/README.md)。科技数值分组用空隙，数值与单位符号间留空隙（平面角度、分、秒除外）。普通行文写“第3章、共12组”，不批量给汉字与数字之间加空格。

1. **先读项目。** 确认目标章节、现有图源、引用键、模板路径和交付要求。新稿复制上表的模板。拒绝把例文中的合成数据当实测数据。
2. **再写结构。** 每章一个一级标题，节、条依次用二、三级标题，不跳级。不手打章号。每个自然段一行，段间空一行。段落、表格、图片、公式、属性块之间均留空行。不要用空格做缩进或空行撑页。
3. **选已验证样式。** 使用[样式表](templates/format/README.md)中的名字，区分段落与字符。禁止写任意 `{font=… size=…}`、段尾 `{line=…}`、内嵌 CSS 或用斜体代替字体。新增样式必须同时更新 reference.docx、对应的最小例句和渲染图。
4. **连接引用。** 图、表、公式、节分别用 fig-、tbl-、eq-、sec- 前缀及小写英文短横线。标识在全文唯一，移动对象时一起移动，禁止按序号改名。引用写成 `见 @fig-response 所示`，中文与键之间留空格。文献用 `[@pandoc-manual]`，必须在项目 .bib 有对应记录。链接章节用 `[测量方法](method.qmd#part-method)`，目标标题显式标注 `{#part-method}`。不要只链接文件名。
5. **保留原始资源。** 用相对路径和正斜杠。width 只控制纸面尺寸。禁止改写、压缩、重采样、替换或转换原图。表格用管道语法，题注与表格隔一空行。合并、嵌套表格没有通过样张验证时不得自行发明标记。
6. **控制改动范围。** 不改无关章节，不因可视化编辑器重排而提交整章差异。旧稿迁移可先保留原编号，关闭自动编号并登记例外，转换完整个引用集合后再开启。不得自动修正存在争议的编号、引文和数据。

## 构建与交付

用 Quarto CLI。VS Code 扩展只提供编辑集成。记录 `quarto --version` 和 `quarto pandoc --version`。本库对照图使用 Quarto 1.11.9 和内置 Pandoc 3.10。模板字体缺失时，交付说明须标出替代风险。

先检查项目的过滤器、扩展和构建钩子。只在可信配置的全新项目副本内运行，禁用代码执行。保留上次有效输出，构建成功并检查完再替换。单篇在 writing 副本内运行第一行，多章在含 _quarto.yml 的副本内运行第二行。

```sh
quarto render paper.qmd --to docx --no-execute
quarto render --no-execute
```

多章输出在 _book。预览可在工作副本运行 `quarto preview --no-execute`。单独指定一种输出格式可能清掉其他产物。不要在 _book 存唯一副本。

| 交付检查 | 阻止通过的情况 |
|---|---|
| 源稿与 Git 差异 | 遗留占位符、虚构来源、私有素材误入公共模板、无关重排 |
| 构建日志 | 命令失败、找不到图片、公式无法转换、引用未解析。警告逐条解释，不以退出码代替验收 |
| DOCX 回读 | 引用落到本地 .qmd、书签缺失、原图字节变化、指定样式缺失、公式成为纯文本 |
| 分页对照 | 截图被行距裁切、图题错页、溢出、缺字、空页。保留输出引擎和页码，未用 Word 检查时注明 |

验收只报告实际检查的范围。HTML 供阅读；提交的 PDF 如需与 Word 一致，从最终 DOCX 用指定 Word 环境导出。不要把本地 example、缓存和未审核的输出加入 Git。
