# quarto-paper 配置说明

完整示例　[《AI智能体入门与实践指南》](examples/ai-agent-guide/README.md) · [PDF](examples/ai-agent-guide/delivery/guide.pdf) · [Word](examples/ai-agent-guide/delivery/guide.docx) · [分章源稿](examples/ai-agent-guide/chapters/) · [图源清单](examples/ai-agent-guide/figures.md)

`quarto-paper` 是一个 Skill。团队用 Git 管理分章源稿、原图和文献，再由 Quarto 合成 Word 和 HTML。Word/PDF 是交付文件，不是多人同时编辑的源稿。

## 1. 环境与安装

| 要做的事 | 需要安装 |
| --- | --- |
| 创建项目，合成 DOCX 或 HTML | Python 3.11+、Quarto CLI；本仓库用 Quarto 1.11.9 验证 |
| 使用中文排版脚本 | 在仓库根运行 `uv sync --locked`；已自行配置 Python 环境的用户也可直接安装脚本声明的依赖 |
| 更新 Word 目录、页码并导出 PDF | Windows 桌面版 Word、`pywin32`；没有 Word 时仍可生成 DOCX，但不要把未更新的域当作最终目录 |

将 [`quarto-paper` 目录](.agents/skills/quarto-paper) 整体复制到项目的 `.agents/skills/`，不要只复制 `SKILL.md`。在支持 Skill 的客户端调用 `$quarto-paper`；其他客户端让 AI 先读 [`SKILL.md`](.agents/skills/quarto-paper/SKILL.md)。

## 2. 跑通第一篇

在仓库根目录运行。示例只使用合成数据，输出写入新的本地目录。

```sh
python .agents/skills/quarto-paper/scripts/start.py paper .scratch/demo
cd .scratch/demo
quarto render paper.qmd --to docx --no-execute
cd ../..
uv run --locked python .agents/skills/quarto-paper/scripts/word_report.py .scratch/demo/paper.docx .scratch/demo/排版稿.docx --layout-only
```

检查 `.scratch/demo/排版稿.docx`。要同时导出 PDF，可在 Windows 上将最后一个命令的输出换成新文件名，并追加 `--word`。完整分节交付见 [Word 交付说明](.agents/skills/quarto-paper/edit.md#word-交付)。

## 3. 配置团队项目

1) 用 `start.py book` 创建[分章示例](.agents/skills/quarto-paper/templates/writing/book)，或直接在现有 Quarto 项目中按章存放 `.qmd`。在 `_quarto.yml` 的 `book.chapters` 设置合成顺序，合稿时从项目根运行 `quarto render --no-execute`，不要只渲染单章验收整本。

2) 图、表、公式用稳定的引用键。修改章序不等于修改引用键。学校、竞赛或期刊另有要求时，在项目内维护模板副本，并将 `format.docx.reference-doc` 指向该副本。见[项目配置示例](.agents/skills/quarto-paper/examples/project.md)。

3) Markdown 源稿和文献索引用普通 Git；团队共享的构建素材（图片、视频、Word 模板等）不分大小，统一按[项目 LFS 配置](.agents/skills/quarto-paper/references/git-assets.md)管理。本地试验稿、缓存和无须共享的构建产物不入库。

## 4. 核查与参考

- 仓库测试：`uv run --locked pytest -q`。要验证实际示例构建，运行前用 `quarto --version` 确认 Quarto 已安装。
- [单篇、分章和 SVG 示例](.agents/skills/quarto-paper/examples/guide.md) · [写作规约](.agents/skills/quarto-paper/edit.md) · [国标条款索引](.agents/skills/quarto-paper/references/standards.md) · [版式样张](.agents/skills/quarto-paper/templates/format/README.md) · [交付检查](.agents/skills/quarto-paper/references/check.md)。
