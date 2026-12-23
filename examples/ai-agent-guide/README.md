# AI智能体入门与实践指南

[阅读PDF](delivery/guide.pdf) · [下载Word](delivery/guide.docx) · [分章源稿](chapters/) · [图源与许可](figures.md) · [离线练习](practice/report.html)

资料截至2026年12月23日。本目录是独立于通用技能的公开分章工程。直接阅读成品可下载delivery中的两个文件。复用源稿时请克隆本仓库并拉取Git LFS原件，以便取得模板、原图和排版脚本。

## 从哪里读起

第一次接触智能体，可以先读第1章，分清模型、应用和智能体。第3章按厂商分别介绍产品、模型定位、编程工具、价格和地区。第4章把同样的信息按用途和价格并排比较，并按每次输入1万Token、输出1000Token给出费用算例。各厂商小节配有操作示意，dot和Skydive分别演示持续委托和实时桌面操作。第5章从选定目录到验收文件演示一次完整任务，选用一种客户端即可。

| 需要解决的问题 | 章节与材料 |
|---|---|
| 智能体如何使用文件和工具 | [认识智能体](chapters/introduction.qmd)、[基本原理](chapters/fundamentals.qmd) |
| 选择产品与核算费用 | [国内外产品](chapters/models.qmd)、[订阅和API](chapters/subscriptions.qmd) |
| 安装后怎样开始第一项任务 | [客户端操作](chapters/applications.qmd)、[官方下载入口](appendix.qmd) |
| 管理Skills、MCP与服务账户 | [工具扩展](chapters/extensions.qmd)、[CC Switch与Magpie](chapters/management.qmd) |
| 检查智能体的工作 | [实践案例](chapters/practice.qmd)、[排错与安全](chapters/troubleshooting.qmd)、[总结](chapters/conclusion.qmd) |

## 源稿和素材

- [_quarto.yml](_quarto.yml)控制章节顺序、模板和输出。封面信息在配置中，摘要和关键词在[index.qmd](index.qmd)中。
- [sources.bib](sources.bib)保存网络文献，[online.csl](online.csl)将正文引文的方括号和序号整体排为右上标。[references.qmd](references.qmd)汇集实际引用。文末条目的编号与图表、公式引用保持正常基线。交付脚本核对正文引文与文末条目的对应关系。
- [assets/lfs](assets/lfs/)保存Word参考模板和46幅图。22幅来自上游公开项目，22幅为本例绘制的示意图和统计图，2幅来自本例网页实测。外部原件的固定版本、许可和校验值见[图源清单](figures.md)。Qwen Code的progress-completed.png沿用上游文件名，原始编码为JPEG。随图分发请保留[许可声明](licenses/)。
- [spaces.lua](spaces.lua)与参考模板取自本仓库[quarto-paper](../../.agents/skills/quarto-paper/)。[build.py](build.py)复用仓库排版程序，保留图题与插图同页，设置代码段左对齐，清理Word自动写入的编辑者属性。成品单独保存在delivery中。

## 重新构建

使用Windows桌面Word、Quarto、Python 3.11及以上版本、uv和Git LFS。在仓库根目录完成以下操作。先阅读项目配置、过滤器、交付脚本及模板，确认本地副本可信。

```sh
git lfs pull
uv run --locked --extra word python examples/ai-agent-guide/build.py guide-check
```

本命令将项目复制到临时目录，调用`quarto render --to docx --no-execute`，再由桌面Word更新域与目录、导出PDF，校验图片后生成`.scratch/guide-check/guide.docx`和`guide.pdf`。重复构建时换一个输出目录名。核对分页、链接和元数据以后，再选择是否更新delivery。源稿构建与第8章的练习程序相互独立。

## 复核练习

[企鹅观测表](practice/penguins.csv)取自[palmerpenguins固定版本](https://github.com/allisonhorst/palmerpenguins/blob/8957207b78d6ccd1b4654a9dd9c9041b657478ab/inst/extdata/penguins.csv)，由Palmer Station LTER提供。[项目说明和原始研究引用](https://allisonhorst.github.io/palmerpenguins/)列明数据按CC0提供。保留原始字段、缺失标记和单位。

下载后用浏览器打开[report.html](practice/report.html)。勾选筛选条件，检查Adelie和Gentoo两组是否保留。命令行练习使用Python标准库。在Git Bash中从仓库根目录运行以下命令。

```sh
cd examples/ai-agent-guide/practice
python summary.py
python test_summary.py
python -X utf8 report.py > report.html
```

[summary.py](practice/summary.py)输出三组统计值，[expected.csv](practice/expected.csv)保存预期结果。[report.py](practice/report.py)据此生成离线网页。[mass-audit](practice/mass-audit/)提供可单独试用的示例技能。模型使用和多智能体分工属于操作示范，案例验证覆盖本地程序和网页交互。
