# 写作指南（一页）

> 给人和 AI 的"写之前看一眼"。完整语法见 `docs/markdown-spec.md`；规则明细见 `docs/error-codes.md`。

## 0. 你只需要记住 6 件事

1. **Markdown 是主稿**，Word/PDF 是产物。永远不要手改 `build/*.docx`。
2. **一段写一行**，段间空一行。不要用空行、空格、软回车做版式。
3. **编号全部自动生成**。标题、图、表、公式都只写稳定 ID `{#sec:xxx}` `{#fig:xxx}` `{#tab:xxx}` `{#eq:xxx}`，正文里引用写 `[@fig:xxx]`。
4. **图题写在 `![这里](路径)` 的方括号里**（图下）；**表题写在表格下一行 `: 这里`**（表上）。
5. **公式用 `$…$` / `$$…$$`，不写 `\tag`**；编号用 `$$ {#eq:xxx}`。
6. **文献写 `[@key]`**，条目在 `references.toml`。

## 1. 新建项目

```bash
uv run docxmgr init my-report --title "设备验收报告"        # 中文骨架
uv run docxmgr init my-report --title "Sensor Report" --language en
cd my-report
uv run docxmgr lint      # 源稿检查
uv run docxmgr build     # → build/<id>.docx（--pdf 同时出 PDF，需 Word 或 LibreOffice）
uv run docxmgr verify    # 源稿 / DOCX / PDF 三级验收
```

目录：

```
my-report/
├─ document.toml        项目清单：部件顺序、profile、模板、封面元数据
├─ assets.toml          资源清单：图片 ID / 路径 / 来源 / 许可 / 哈希
├─ references.toml      文献条目
├─ templates/base.toml  排版基准模板规格 → base.docx（生成物，勿手改）
├─ front/abstract.md  body/01_xxx.md  appendix/a_xxx.md   正文
└─ assets/              图片
```

加一章 = 在 `body/` 新建 `.md`，再到 `document.toml` 的 `[[parts]]` 里按顺序登记。**没登记的文件不参与构建**。

## 2. 一章的最小骨架

```markdown
# 总体设计 {#sec:design}

本章说明总体方案。系统构成如[@fig:arch]所示。

![系统构成](../assets/arch.svg){#fig:arch width=100mm}

## 关键参数 {#sec:params}

参数见[@tab:params]，由[@eq:gain]计算。

| 参数 | 符号 | 数值 |
|:---|:---:|---:|
| 增益 | $K_p$ | 2.5 |
: 关键参数 {#tab:params}

$$
K_p = \frac{u}{e}
$$ {#eq:gain}

式中，$u$ 为输出，$e$ 为偏差。相关方法见[@T1]。
```

## 3. 常见错误（lint 会报，带位置和建议）

| 症状 | 原因 | 修法 |
|---|---|---|
| `MD/HEADING-NUMBER-HANDWRITTEN` | `# 3 总体设计` | 去掉编号，加 `{#sec:design}` |
| `XREF/LITERAL-REF` | 正文写了 `图3.1` | 改 `[@fig:arch]` |
| `XREF/UNRESOLVED` | `[@fig:archc]` 打错或目标没写 ID | 改 ID 或补 ID |
| `STRUCT/DUP-ID` | 两处用了同一个 ID | 改其中一个 |
| `STRUCT/FIG-WITHOUT-CAPTION` | `![](x.png)` 方括号为空 | 填图题 |
| `STRUCT/CAPTION-DETACHED` | 表格和 `: 表题` 之间有空行 | 删空行 |
| `STRUCT/TABLE-COLUMN-COUNT` | 某行少/多一列 | 对齐列数 |
| `MATH/TAG-NOT-ALLOWED` | `\tag{3.1}` | 删 tag，加 `$$ {#eq:id}` |
| `MD/RAW-HTML` | `<div>`/`<br>`（表外） | 删除；表内换行可用 `<br>` |
| `MD/UNSUPPORTED-HR` | `---` 分隔线 | 删除 |
| `ASSET/MISSING` / `ASSET/LFS-POINTER` | 图不存在 / 只拉到了 LFS 指针 | 补文件 / `git lfs pull --include=<路径>` |
| `TEXT/QUOTE-STRAIGHT` | `"引号"` | 改 `"引号"`（可 `--fix`） |

`uv run docxmgr rules explain <RULE-ID>` 看某条规则在当前项目的级别和来自哪一层。

## 4. `--fix` 能做什么、不能做什么

`docxmgr lint --fix`（先 `--dry-run` 看 diff）只做**确定性**修订：去标题编号、去 `\tag`、直引号→弯引号、去硬回车/尾空格/连续空格、HTML 实体→字符、半角标点→全角、范围号→"～"。
**不会**改句式、事实、数值、术语选择——那些只报不修，由人决定。公式、代码、链接、文献条目永远不碰。

## 5. 协作流程

```
和 AI 编辑受限 Markdown + 配置  →  git commit / PR 审核与合并
构建需要的二进制素材（图片、模板）→  Git LFS，按需拉取（docxmgr assets check 会告诉你缺什么）
docxmgr build                        →  build/ 下的 DOCX + PDF
队友用 Word 审阅                      →  docxmgr review export 发出带基线 ID 的审阅稿
收回 Word 稿                          →  docxmgr review import：三方核对，输出候选补丁（dry-run）
人批准                                →  应用补丁到 Markdown，再 lint/build
```

Word 改动**不会**自动成为主稿；它只会变成待批准的候选补丁。

## 6. 给 AI 的约束

- 只用 `docs/markdown-spec.md` 列出的语法；不确定就不写。
- 不改数值、事实、引用；不改 ID；不删 `<!-- -->` 注释。
- 不把内部工作标记（待写/缺口/来源文件名）写进正文。
- 不上传项目正文到任何外部服务；lint/build 全部本地运行。
- 每次只改一个逻辑主题；一段一行，让 diff 可读。
