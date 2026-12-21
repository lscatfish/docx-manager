# 多章工程

将本目录复制到新项目。在副本根目录放入 [reference.docx](../../format/reference.docx) 和 [response.png](../response.png)，保持这两个文件的名字。切到副本根目录，运行 `quarto render --no-execute`。输出位于 `_book/`。该目录随渲染重建，不要存放唯一稿件。

从 index.qmd 看摘要和章间链接，method.qmd 看公式、表内图片和文献，results.qmd 看跨章引用，references.qmd 放参考文献。新增章节时同步更新 _quarto.yml 的 chapters。替换合成数据和图片后，检查引用仍指向同一对象。

正式项目由团队选定引文样式，默认输出只演示流程。
