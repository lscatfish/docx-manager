# 阶段 2：最小生成闭环 — 过关报告

> 状态：**完成**（2026-12-20，tag `stage-2`）。本节只陈述可复核的证据；每个数字都能用下面的命令在本机重现。
> 设计依据：ADR 002（Markdown 方言）、003（公式后端链）、004（DOCX 渲染策略）、005（三级验收与后端标注）、007（来稿回收三通道）。
> 过程记录：`docs/work-log.md` 2026-12-20 19:55 / 20:20 两节。

## 1. 任务书的过关标准与对应证据

| 任务书原文 | 证据 | 命令 |
|---|---|---|
| 一份小样稿打通 Markdown/图片/公式 → DOCX | 示例 A：11 页，`0 error`；示例 B：4 页 | `uv run docxmgr -C examples/acceptance-report build --pdf` |
| 提供至少一个可核对渲染 | 两样例均由 **Word** 桌面版真实渲染（更新域/目录、重分页、导出 PDF），页图人工核对；4 个 `word` 标记测试自动断言 PDF 结构 | `uv run pytest -m word -v` |
| 样稿含标题、表、图、公式、交叉引用 | 标题 3 级 + 附录；三线表 4 张；矢量 SVG 1 + PNG；OMML 13 个（显示式含子式 (2.2a)(2.2b) + 行内）；REF 域 14 个（图/表/式/节/附录） | `uv run docxmgr -C examples/acceptance-report verify --levels source,docx,pdf --backend word` |
| 换一套模板用同一包可出 Word | 示例 B 用 **en-technical-report** profile（Letter、Calibri、`Figure 1.1`、罗马页码）；同一 CLI、同一渲染器，只换 `document.toml` | `uv run docxmgr -C examples/sensor-calibration build --pdf` |

**阶段 0 报告 §6 的样例定义对照**（A 中文验收报告 / B 英文校准报告）：

| 项 | 要求 A | 实际 A | 要求 B | 实际 B |
|---|---|---|---|---|
| 表 | 2 张三线表（含右对齐数字列） | 4 张，`Range` 列右对齐 | 1 张 | 3 张（正文 1 + 结果 1 + 附录 1） |
| 公式 | ≥6（行内 + 独立含编号、矩阵、cases） | 13 个 OMML，含子式编号与 `\frac`/`\sum`/`\bar` | ≥3 | 12 个 |
| 交叉引用 | 图/表/式/节 各 ≥1 | 图 2.1、表 1.1、式（2.2b）、附录A | 图/表/式 | Figure 1.1、Table 1.1、(1.1)、Appendix A |
| 文献 | 3 条（期刊/专著/电子资源） | 3 条，GB/T 7714-2015 顺序编码制，悬挂缩进，上标引用 | 无 | 无（证明角色可缺省） |

## 2. 架构落点

```
Markdown ──parse──▶ 中立模型 (md/model.py)          ← 唯一解析，lint/verify/build 共用
                ──number──▶ 显示号 + Target (md/numbering.py)  ← 编号由顺序派生，引用跟 ID
                ──render──▶ DOCX (render/*.py)      ← 格式一律经样式；直接格式只用于几何量
                ──backend──▶ PDF (render/backend.py) ← Word COM 首选 / LibreOffice 兜底，后端名写进报告
```

| 模块 | 职责 | 关键决定 |
|---|---|---|
| `md/parser.py` | markdown-it + 自定义块规则（`$$` 块、`: 题注`、`\pagebreak`、属性 `{#id}`）；词法扫描 | 从表格规则吞掉的正文行里剥出表题；任何 `kind:name` 都发射 XRef，kind 合法性交 profile |
| `md/numbering.py` | 章/节/图/表/式显示号；附录独立编号域（A.1）；子式 a/b/c | 显示号与稳定 ID 分离；重排后引用自动同步（回归测试 `test_numbering_is_derived_from_order…`） |
| `render/math.py` | latex2mathml → MML2OMML.XSL → `m:oMath` | XSL 按注册表/Office 目录发现，不硬编码版本路径；无后端 → 每个公式各报一条带位置的 `MATH/NO-BACKEND` |
| `render/docx_writer.py` | fldChar 域、书签、三线表（单元格 `tcBorders`）、原生 SVG（裸 Part + `asvg:svgBlip` + PNG 后备，sha1 去重） | python-docx 的 ImageParts 不认 SVG，手写 Part + content-type |
| `render/blocks.py` | 标题/段落/图组/三线表/公式（居中制表位 + 右对齐编号）/列表/引用/代码 | REF 书签只包**编号 run**（否则域带回公式本体）；关键词段落用 `plain_text` 识别（`**关键词**` 是 Emph，无 `.text`） |
| `render/document.py` | 按 `[[parts]]` 装配、分节、页码格式、封面、TOC 域、参考文献 | 有 CFG error 不写半成品（退出 3）；临时文件 + replace（H9） |
| `render/backend.py` | Word COM（更新域/目录 → PDF）/ LibreOffice headless | **不把刷新后的域写回 .docx**（见 §4） |
| `render/citations.py` | GB/T 7714-2015 顺序编码制 | 上标经 `Citation` 字符样式，不写直接 `vertAlign` |
| `render/assets.py` | 路径越界/缺失/LFS 指针/SVG 安全体检/resvg PNG 后备 | 后备 PNG 缓存键 sha256；Word 用矢量 SVG 不受 resvg 中文字体限制 |

## 3. Word 真实渲染核对（人工看图 + 自动断言）

页图：`.scratch/build/pngA/p00{1..11}.png`、`pngB/p00{1..4}.png`（`render.backend.pdf_to_pngs`，scale 1.3）。核对项：

| 页 | 核对内容 | 结果 |
|---|---|---|
| 封面 | 黑体居中、字段对齐、日期 | ✓ |
| 摘要 | "摘　要"标题（AbstractTitle 样式）、关键词段落落 Keywords 样式 | ✓ |
| 目录 | 由 Word `TablesOfContents.Update()` 刷新，页码正确，条目 `1.2 验收对象` 编号与文字间有空格 | ✓（曾显示 `1Overview`，修于 H1 `chapter_separator`） |
| 正文 | 矢量 SVG（含中文活文本）、图组 (a)/(b) 子题、三线表 1.5/0.75/1.5 pt、原生 OMML 子式编号右对齐 | ✓ |
| 引用 | REF 域 `图2.1`/`表1.1`/`式（2.2b）`/`附录A`，无"错误!未找到引用源" | ✓ |
| 文献 | 悬挂缩进、`[1]` 上标（Citation 字符样式） | ✓ |
| 附录 | `附录A  标题`、式号 (A.1)、表号 附表A.1 | ✓ |

自动断言（`tests/test_word_render.py`，标记 `word`，需桌面版 Word；普通 CI 用 `-m 'not word'` 跳过）：页数 11/4、关键文本、TOC 已刷新（无"按 F9"）、REF 无错、`<m:oMath`、`.svg` 部件、`svgBlip`、content-type。

## 4. 阶段 2 期间实测抓到并修的缺陷（全部有回归测试或已验证渲染）

| # | 缺陷 | 根因 | 修法 | 发现方式 |
|---|---|---|---|---|
| 1 | 表格边框成 12 磅粗黑条 | profile 键 `border_top_pt` 实为 1/8 磅单位，渲染器又 ×8 | 键改名 `_eighth_pt`，渲染器不再 ×8 | 看页图 |
| 2 | REF 域把公式本体带回正文 | 书签包住整个公式段 | 书签只包编号 run | 看页图 |
| 3 | 目录显示 `1Overview` | H1 `label_pattern` 未加分隔符；Word TOC 裁掉 run 尾空格 | `xml:space="preserve"` + H1/附录加 `chapter_separator` | 看页图 |
| 4 | 附录引用报 UNKNOWN-KIND | profile `[xref]` 缺 `app`；附录 label 是"附录A"非裸字母 | 两 profile 加 `[xref.app]`；附录 H1 注册 kind=app | 实跑 |
| 5 | 关键词段落用直接格式 `w:b` | `**关键词**` 是 Emph，`join(n.text)` 漏掉 | `model.plain_text()` 递归展开 | **verify 首跑** |
| 6 | 引用上标写直接 `vertAlign` | 渲染器 `r.font.superscript = True` | Citation 字符样式（两 profile + 四套 base.toml） | **verify 首跑** |
| 7 | 引用块 `> …` 里的行内内容从不检查 | `_inlines_of` 漏了 `Quote` | 补上 | **verify 首跑**（OMML 12≠11） |
| 8 | `--strict` 崩溃退出 5 | `Collector` 无 `has_warn` | 加属性 | 子代理实跑 |
| 9 | `--pdf` 无后端仍退出 0 | 要求的产物未交付 | 退出 1，DOCX 仍写出 | 子代理实跑 |
| 10 | 清单 `[profile]` 无 name 无 path 时 assert 崩 | `load_profile` 的 `assert` | `CFG/PROFILE-NOT-FOUND` 退出 3 | 写测试时 |
| 11 | 7 条被代码引用但从未登记的规则（触发即 KeyError→退出 5） | 渲染器新增诊断没同步登记 | 全部登记；`test_rule_registry_integrity` 守门 | 审计 |

## 5. 决策留档

- **不把 Word 刷新后的域写回 `.docx`**（`render/backend.py` 注释）。试过 `SaveAs2`：Word 重写整个 `styles.xml`（`styleId`→`a1/14/21`、样式名本地化为"书目1"、删未用的 `TOC 2/3/Bibliography`、插空段），verify 立刻报 7 条。`.docx` 保留 python-docx 写出的干净 OOXML；目录在 Word 打开后 F9 刷新；`DOCX/TOC-FIELD` 对占位只记 info。代价：交付 `.docx` 前需 F9——写进规则 suggestion。
- **表题/图题间距在样式上，不在段落上**（ADR 004）。回归测试若查段落 `w:spacing` 就是逼渲染器写直接格式。
- **词法只在 `$$` 块内报 `MATH/TAG-NOT-ALLOWED`**：行内 `$…$` 里是非法 LaTeX、代码块里是文本；这样 lint 报的位置 = `--fix` 能修的位置（H8）。
- **`MD/LEGACY-EMBED` 不可自动修**：`![[path]]` → `![题注](path){#fig:id}` 需要题注文字与稳定 ID，无法从路径确定。元测试保证"标 fixable 就有实现"。

## 6. 已知限制（诚实标注）

| 限制 | 影响 | 处理 |
|---|---|---|
| GitHub 托管 Windows runner 没有桌面版 Word | CI 的 `word-render` 作业只跑 `pytest -m word`，在托管 runner 上整模块 skip（退出码 5 当通过） | 需 self-hosted runner 才能真正验证渲染；yml 注释已写明 |
| resvg 生成的 PNG 后备不渲染中文活文本 | 只影响不支持 SVG 的查看器/旧 Word；Word 用矢量 SVG | 已知，resvg-py 字体链限制 |
| `aligned` 环境回退为 `matrix` | 对齐可能丢失 | `MATH/ENV-FALLBACK` info 提示 |
| 图组当前每行一张 | 并排布局未做 | profile `figure_group.per_row` 已预留，待实现 |
| 页眉 `{{part}}` 替换按部件 | 多部件页眉文字未变化 | 待实现 |
| `.docx` 目录为占位 | 需 F9 | 见 §5 |

## 7. 下一阶段入口

阶段 3（格式检查器与规则库）的 `lint` / `verify` / 历史回归已在阶段 2 收口前提前落地（见 work-log 20:40 / 21:05 节）；剩余：`docs/stage-3/README.md`、TEXT 语料规则（术语/缩写）、PDF 级 `CAPTION-SEPARATED` / `EQUATION-SPLIT`。
