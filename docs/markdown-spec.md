# 受限 Markdown 规格（markdown-spec）

> **这是唯一权威定义**。渲染器（`docxmgr build`）和检查器（`docxmgr lint`）都按本文实现；
> 规则 ID 见 `docs/error-codes.md`。AI 写稿前只需读本文 + `docs/authoring-guide.md`。
> 方言基线：CommonMark 0.31（markdown-it-py）。**本文没写的语法一律不支持**，遇到会报错而不是静默降级。
> schema 版本：`markdown-spec/1`（`docxmgr --version` 对应的包版本须 ≥ 0.1.0）。

## 0. 一句话原则

- **Markdown 是唯一正文主稿**；Word/PDF 是产物。
- 一段一逻辑块，不硬折行；编号全部自动生成，正文里只写**稳定 ID**，不写显示号。
- 用不到的语法不写；拿不准就不写。未知内容会以 `MD/…` 错误报出，不会被吞掉。

## 1. 文件与编码

| 项 | 规定 | 违规规则 |
|---|---|---|
| 编码 | UTF-8，无 BOM | `MD/BOM`（info，可 fix） |
| 换行 | LF | `MD/CRLF`（info） |
| 缩进 | 空格，不用 Tab；行首不留 ≥4 空格 | `MD/TAB`、`MD/INDENTED-BLOCK` |
| 文件角色 | 由 `document.toml` 的 `[[parts]]` 显式指定；未入清单的 `.md` 不参与构建 | `MD/FILE-NOT-IN-MANIFEST`（warn） |
| 文件开头 | 第一个块必须是 `#` 一级标题 = 本部件标题（角色 `markdown` 且 `numbered = true` 时） | `STRUCT/PART-TITLE-MISMATCH` |

## 2. 元数据

正文文件**不写** front matter。项目元数据（标题、作者、日期、封面字段）统一放在 `document.toml` 的 `[meta]`。
> 历史稿若有 `---` front matter，迁移时移入 `[meta]`；直接出现会按 `MD/UNSUPPORTED-HR` 报错。

## 3. 标题

```
# 总体设计 {#sec:design}          ← 一级 = 部件（章/附录）标题，每文件一个
## 总体架构 {#sec:architecture}   ← 二级
### 数据流 {#sec:dataflow}        ← 三级
#### 说明                         ← 四级：允许，默认不编号、不进目录
```

- ATX 井号标题，最多到 `####`（profile `heading.max_depth`，默认 4；`STRUCT/HEADING-DEPTH`）。
- **不要手写编号**（`# 3 总体设计` → `MD/HEADING-NUMBER-HANDWRITTEN`，可 fix）；显示号由工具按章节顺序生成，章号后两个空格、其余一个空格（profile `heading.separator`/`chapter_separator`）。
- 层级不能跳（`#` 直接到 `###` → `STRUCT/HEADING-SKIP`）。
- 稳定 ID：`{#sec:<slug>}`，slug 为 `[A-Za-z0-9_-]+`，全项目唯一（`STRUCT/DUP-ID`）。ID 一旦被引用就不要改。
- 标题文字非空（`MD/EMPTY-HEADING`）；只用行内文本，不用强调/代码/链接。
- 一级标题要不要编号由角色决定（`roles.<role>.numbered`）：摘要、目录、参考文献不编号；正文、附录编号。附录标签（如 `A`）来自清单 `[[parts]].label`，不写在标题里。

## 4. 段落与行内

```
普通段落。一段一逻辑块，句间不换行；**粗体**、*斜体*、`行内代码`。

行内公式 $x_i + \alpha$，独立公式见 §7。引用文献 [@T1]，交叉引用见 §8。
```

| 语法 | 支持 | 说明 |
|---|---|---|
| `**粗体**`、`*斜体*` | ✓ | 不叠加（`***…***` 报 `MD/UNKNOWN-EXTENSION`） |
| `` `code` `` | ✓ | 行内代码内不做任何文字规则 |
| `[文字](url)` | ✓ | 仅 `http:`/`https:`/`mailto:`/相对路径；其他 scheme → `XREF/LINK-SCHEME`；相对路径不存在 → `XREF/BROKEN-LINK` |
| 自动链接 `<https://…>` | ✗ | 写成 `[文字](url)`；裸 `<` 会被当成 HTML |
| `~~删除线~~` | ✗ | `MD/UNSUPPORTED-STRIKE` |
| 硬换行（行尾两空格或 `\`） | ✗ | `MD/UNSUPPORTED-HARD-BREAK`，可 fix |
| `&amp;` 等 HTML 实体 | ✗ | 直接写字符；`MD/UNSUPPORTED-ENTITY`，可 fix |
| 下标/上标标记 | ✗ | 用公式 `$x_i$` |
| 软换行 | 中文段落多行写 | 允许但提示 `TEXT/HARD-WRAP`（info）：一段写成一行更利于 diff |

段落内连续空格/行尾空格 → `TEXT/DOUBLE-SPACE`、`TEXT/TRAILING-SPACE`（warn，可 fix）。

## 5. 列表

```
- 无序项
- 无序项
  1. 嵌套有序项（最多 3 层，profile list.max_depth）
```

只支持 `-`/`*` 无序与 `1.` 有序；不支持任务列表（`- [ ]`）、定义列表、起始编号（`3.`）、 loose list 里的多段落项。列表项内允许段落、行内语法、嵌套列表；**不允许**列表项里放图/表/公式块。

## 6. 图与图组

```
![系统构成示意](../assets/architecture.svg){#fig:arch width=100mm}

（a）输入信号 ![子图 a](../assets/a.png)
（b）输出响应 ![子图 b](../assets/b.png)
: 两路信号对比 {#fig:compare}
```

- **单图**：一个段落里只有一个图片语法。`alt` 文本就是图题（不能为空：`STRUCT/FIG-WITHOUT-CAPTION`）；`{#fig:<slug>}` 稳定 ID。
- 属性块可放在图片后：`width=120mm` / `width=80%` / `height=…`（单位 mm、cm、px、%；未写则按图片原始尺寸并受 profile `figure_max_width_mm/height_mm` 限制）。
- **图组**：连续多行图片（alt = 子图题，可写 `（a）…`）+ 紧接一行 `: 总图题 {#fig:id}`。布局（每行几张、并排/堆叠）由 profile `[layout.figure_group]` 决定；写稿人不用管排版。
- 路径：相对所在 `.md`（清单 `assets.path_base = "file"`）或相对资源根（`"root"`）；必须在项目内（`ASSET/OUTSIDE-ROOT`）；只能是 `png/jpg/jpeg/svg`（`ASSET/UNSUPPORTED-FORMAT`）；`http(s)://` 图片不会被下载（`ASSET/REMOTE-URL`）。
- 每张图应在 `assets.toml` 登记（ID、来源、许可、哈希；`ASSET/UNREGISTERED` warn）。SVG 是否原生嵌入由资产条目 `embed` 决定，不靠文件名。
- **图题在图下方**、**表题在表上方**——这是 profile 的 `caption_position`，写稿人不需要也不能插空行或文字来控制。
- 不要用表格放图片做并排（→ `STRUCT/IMAGE-IN-TABLE`）。

## 7. 表格

```
| 序号 | 项目 | 数值 |
|:---:|:---|---:|
| 1 | 温度 | 25.0 |
| 2 | 压力 | 101.3 |
: 实测数据 {#tab:data}
```

- 管道表，首尾竖线可省；对齐用 `:---`/`:---:`/`---:`（渲染时按 profile 映射到单元格对齐）。
- 每行列数必须等于表头（`STRUCT/TABLE-COLUMN-COUNT`——解析器会静默截断多出的列，所以这是 error）。
- 单元格内容：行内文本、行内公式、`**粗体**`；换行只用 `<br>`（**唯一允许的原始 HTML**）；不放图片、列表、代码块、合并单元格。
- **表题**：表格**下一行**以 `: ` 开头，可带 `{#tab:<slug>}`；中间不能有空行（`STRUCT/CAPTION-DETACHED`）。表题不是必填，但被引用的表必须有 ID。
- 表头行在跨页时自动重复；行不跨页拆分（profile `repeat_header`/`cant_split`）。
- 三线表边框、字号、对齐由 profile 决定，写稿人不写任何样式。

## 8. 公式

```
行内：令 $x_i$ 为第 $i$ 个样本。

$$
y = kx + b
$$ {#eq:line}

子式（每行一个编号）：
$$
u = \frac{\partial \psi}{\partial y}, \quad
v = -\frac{\partial \psi}{\partial x}
$$ {#eq:stream sub}
```

- 行内 `$…$`：定界符内侧不能有空格（`$ x $` 不识别）；不在中文与数字之间使用 `$`（`allow_digits=False`）。
- 独立公式 `$$…$$`：`$$` 各占一行；结尾 `$$` 同行可跟 `{#eq:<slug>}`，加 `sub` 表示**多行子式**（按行各编一个号，如 (3.4a)、(3.4b)）。
- **不要写 `\tag{}`**（`MATH/TAG-NOT-ALLOWED`，可 fix）、不要写 dollarmath 的 `$$…$$ (label)`。编号由工具生成，pattern 在 profile（默认 `（{ch}.{n}）` 全角括号）。
- LaTeX 子集：latex2mathml 支持的范围 + profile `[math.macros]` 登记的项目宏；未登记宏 → `MATH/UNKNOWN-MACRO`。`aligned` 等环境会被回退为 `matrix`（对齐可能丢失，`MATH/ENV-FALLBACK` info）。
- 公式后**不要插空段**；不要用公式做排版装饰。公式转换失败 → `MATH/CONVERT-RESIDUE`（error，带位置）。
- "式中，$x$ 为…"这类说明紧跟公式写普通段落即可。

## 9. 交叉引用与文献引用

```
如[@fig:arch]所示，数据见[@tab:data]，由[@eq:line]得，见[@sec:architecture]。
子图/子式：[@fig:compare@a]、[@eq:stream@b]。
文献：……已有研究[@T1]；多处[@T1; @T2]。
```

| 写法 | 含义 | 渲染（zh 基线） |
|---|---|---|
| `[@fig:<id>]` | 引用图 | 图3.1（REF 域，Word 内可 Ctrl+点击跳转） |
| `[@tab:<id>]` | 引用表 | 表3.2 |
| `[@eq:<id>]` | 引用公式 | 式（3.1） |
| `[@sec:<id>]` | 引用节/章 | 3.2节 |
| `[@fig:<id>@<sub>]`、`[@eq:<id>@<sub>]` | 子图/子式 | 图4.7（b）、式(3.4b) |
| `[@<bibkey>]`、`[@k1; @k2]` | 文献 | 上标 [1]、[1-2] |

- kind 前缀（`fig/tab/eq/sec`）由 profile `[xref]` 定义；未登记前缀 → `XREF/UNKNOWN-KIND`；目标不存在 → `XREF/UNRESOLVED`（error）。
- **不要手写显示号**（`如图3.1所示`、`式（2.5）`、`第4.6.2节`）——重排后不会同步，报 `XREF/LITERAL-REF`（warn，迁移工具可自动改写）。
- 文献 key 不含 `:`；叙述式 `@T1`、`[-@T1]` 不支持。文献条目在 `references.toml`，格式由 profile `citations.style` 决定（如 `gbt-7714-2015-numeric` 顺序编码制，上标、连续 ≥3 合并为区间）。
- 正文中的"图/表/式"字样若**不是**引用（如"图表清晰"），写成 `图\表` 或调整措辞避免误报；检查器只匹配 `图\d`、`表[A-Z\d]`、`式（\d` 形态。

## 10. 代码块、引用块、注释、分页

```
​```python
def f(x):
    return x + 1
​```

> 引用块：每段以 > 开头；整段原样，不做中文空格/标点规则。

<!-- 这是写作备注，不会进入产物，但会保留在锚点映射里 -->

\pagebreak
```

| 语法 | 支持 | 说明 |
|---|---|---|
| 围栏代码块 ```` ```lang ```` | ✓ | 原样、等宽样式 `code.block`；不染色、不执行 |
| 缩进 4 空格代码块 | ✗ | `MD/INDENTED-BLOCK` |
| 引用块 `>` | ✓ | 样式 `quote`；角色 `verbatim = true` 时整部件按此处理（心得体会类） |
| HTML 注释 `<!-- -->` | ✓ | 不渲染 |
| `\pagebreak` 单独一行 | ✓ | 显式分页（渲染为 `w:br type=page` 或下一段 `pageBreakBefore`） |
| 水平线 `---`/`***` | ✗ | `MD/UNSUPPORTED-HR` |
| 脚注 `[^1]` | ✗ | `MD/UNSUPPORTED-FOOTNOTE`（内容并入正文或改为文献） |
| 原始 HTML | ✗（表内 `<br>` 除外） | `MD/RAW-HTML` |
| `:::` 容器、`{...}` 独占一行、`%%` 等 | ✗ | `MD/UNKNOWN-EXTENSION` |
| 引用式图片/链接 `![a][b]`、`[b]: url` | ✗ | `MD/UNSUPPORTED-REF-IMAGE`、`MD/UNSUPPORTED-REF-DEF` |

## 11. 明确不做的事

- 不在 Markdown 里写任何版式（空行垫距、对齐、字体、分节）。分节由角色决定，分页只认 `\pagebreak`。
- 不放外部链接图片、不放未登记资产、不放 Office 文档/压缩包。
- 不把"写作要点/待写/缺口/素材见某文件"等工作标记留在正式稿（`TEXT/PLACEHOLDER-TEXT`）。

## 12. 错误示例速查（每条都有 fixture：`tests/fixtures/md/invalid/*.md`）

| 这样写 | 问题 | 应该写 |
|---|---|---|
| `# 3.1 总体设计` | 手写编号 | `# 总体设计 {#sec:design}` |
| `![图](a.png)` 换行 `^ 图3.1 说明` | 旧拼法；alt 空 | `![说明](a.png){#fig:design}` |
| `^^表3.1 数据` 在表上方 | 旧拼法 | 表格下一行 `: 数据 {#tab:data}` |
| `![[图片/架构.svg]]` | 旧拼法 | `![架构](assets/arch.svg){#fig:arch}` |
| `$$ E=mc^2 \tag{3.1} $$` | 手写编号 | `$$ E=mc^2 $$ {#eq:mass}` |
| `[T1]`、`[S1-2，S1-3]` | 旧拼法 | `[@T1]`、`[@S1-2; @S1-3]` |
| `如图3.1所示` | 手写显示号 | `如[@fig:arch]所示` |
| `<div align="center">…</div>` | 原始 HTML | 删除；对齐由样式决定 |
| 图后两个空行"留白" | 空行不承担版式 | 删除；间距由 profile 控制 |
| 行尾两个空格换行 | 硬回车 | 写成一段，或拆成两段 |

## 13. 迁移映射（旧稿 → 本规格）

完整的 17 条映射与注意事见 `docs/decisions/002-Markdown方言.md` §"历史拼法兼容映射"。迁移器属项目层脚本，核心只提供"显示号一致性核对"。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| markdown-spec/1 | 2026-12-20 | 初版（ADR 002） |
