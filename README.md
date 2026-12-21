# Quarto 论文写作 Skill

团队用 Git 管理可读的 Quarto Markdown、文献和原图。Quarto 负责排版及引用，桌面 Word 可进一步生成分节页码、目录和 PDF。

**直接复制 [.agents/skills/quarto-paper](.agents/skills/quarto-paper) 整个目录即可使用。** 支持 Skill 的客户端调用 `$quarto-paper`。其他 AI 从 [SKILL.md](.agents/skills/quarto-paper/SKILL.md) 开始。所有运行资源都在该目录内。

| 想做的事 | 从这里开始 |
|---|---|
| 跑通第一篇文章 | [可直接执行的示例](.agents/skills/quarto-paper/examples/guide.md) |
| 团队分章和跨章引用 | [分章源稿](.agents/skills/quarto-paper/templates/writing/book) |
| 找写法和效果 | [源码与样张 HTML](.agents/skills/quarto-paper/templates/format/gallery.html) · [Word 样张](.agents/skills/quarto-paper/templates/format/README.md) |
| 适配学校、期刊或竞赛 | [项目要求示例](.agents/skills/quarto-paper/examples/project.md) |
| 审稿或交付 | [写作规约](.agents/skills/quarto-paper/edit.md) · [检查清单](.agents/skills/quarto-paper/references/check.md) |

## 试跑

需要 Python 3.11+ 和 Quarto CLI。在仓库根执行，示例仅含合成数据。

```sh
python .agents/skills/quarto-paper/scripts/start.py paper .scratch/demo
cd .scratch/demo
quarto render paper.qmd --to docx --no-execute
```

生成 paper.docx。查阅 [Word 交付](.agents/skills/quarto-paper/edit.md#word-交付) 了解选装依赖和 PDF 导出。真实稿、项目配置与内部资料另存。Git 发布前核对暂存内容和历史，目录更新不会清除旧提交。
