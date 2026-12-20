# 阶段 0：只读勘察报告

> **性质**：本目录是勘察档案，含私有工程（DigitalTwin）路径与规则摘要，**仅本地留档**；公开发布前需脱敏或移除。
> **原则**：只读、不重构、不迁移、不运行会原地改文件的旧脚本。证据全部带"路径:行号"或"文件 + XML 部件"。
> 完成时间：2026-12-20。原始记录见 `survey-*.md`（子代理分头勘察，lead 抽查核对）。

## 0. 结论摘要（TL;DR）

（待六份 survey 汇总后填写）

## 1. 证据表：真实入口与实际行为

| # | 真实路径 | 它是什么 | 实际行为（关键事实） | 证据 | 应保留的效果 | 移往哪一层 |
|---|---|---|---|---|---|---|
| E01 | `tools/report/README.md` | 工具链手册 | 两条命令 `build.py --out` / `verify.py`；README:51 写"旧版 docx 删掉，只留最新" | README.md:23-51 | 两条命令的简洁入口思想 | 不照搬"删旧版"（任务书要求保留历史） |
| E02 | `tools/report/build.py` | 构建入口（PEP 723） | `build_docx(draft)` → Word COM：`insert_word_svg` → `Fields.Update` → `TablesOfContents(1).Update` → `format_toc` → `Repaginate` → `SaveAs(12)` → `ExportAsFixedFormat(…,17)`；临时目录建在输出目录旁，成功后 `replace` | build.py:50-106 | 原子替换；Word 刷目录/页码/PDF 的完整流程与各阶段计时 | 核心（编排 + 可选 Word 后端） |
| E03 | `tools/report/verify.py` | 验收入口 | 四步 `verify_math → verify_spaces → verify_quotes → page_audit`，每步返回 `{规则: 不合格数}`；退出码 0/1/2 | verify.py:12-43 | 分步汇总表 + 退出码约定 | 核心（验收框架） |
| E04 | `tools/report/build/report_source.py` | 选稿范围与用词常量（**有未提交本地改动**） | 全部项目硬编码：`TITLE_LINE/TOC_*`、`IMAGE_LIMIT_MM`、`MATH_PT`、`SVG_WIDTH_PT/FIGURE_GAP_PT`（按文件名特例）、`WORD_SVG`（20 个路径白名单）、`ABBREVIATIONS/PRODUCT_NAMES/MACHINES/ALIASES`；`chapter_paths` glob `正文/第[1-5]章_*.md` 并按文件名关键字排除 | report_source.py:5-87 | ——（全部是项目数据） | profile（版式/字体/术语默认值）、项目清单（章节顺序、特例、白名单） |
| E05 | `tools/report/build/docx_math.py` | 公式 → OMML | latex2mathml → Office `MML2OMML.XSL` → OMML；预处理表；失败判据 `[\ $ _ ^]`；结构补 `m:ctrlPr` + 字号；独立公式两处制表位 + `（编号）` | docx_math.py:32-112 | 原生可编辑公式、制表位编号、失败检测 | 核心（后端链，ADR 003）；预处理中的项目宏 → profile |
| E06 | `tools/report/build/table_format_config.py` | 表格参数 | `OUTER=12/INNER=6`（1/8 磅）；按**表头元组**硬编码 12 张表列宽百分比；预览尺寸常量 | table_format_config.py:3-32 | 三线表线宽数值本身（作为 profile 默认值的参考） | profile `[layout.table]`（线宽）；列宽 → Markdown 表格属性/项目配置（按表 ID，不按表头文字） |

（E07 起待 survey 回收后补：章节组织、模板样式、图片/LFS、验收规则、历史修订样例）

## 2. 现状流程：现在 输入 → 处理 → 产物 → 检查

（待 survey-build / survey-verify 回收后画定；初稿见 `docs/work-log.md` 17:55 节）

## 3. 目标架构：三层边界

见 `docs/decisions/000-三层边界.md`。要点：

```
通用核心 docxmgr（wheel，无项目知识）
   ▲ 机制：清单/profile 加载、受限 Markdown→中立模型、编号、引用/资产解析、
           规则引擎、DOCX 渲染（模板 + 语义样式映射）、编排、三级验收、审阅回收
profile（声明式 TOML，可换可锁版本）：roles、编号模式、样式映射、版式参数、
           引用文字、图像策略、文献样式、规则级别/参数/例外、术语表
项目实例：document.toml + assets.toml + references.toml + Markdown + 资源 + 基准模板(只读)
```

## 4. 规范登记草表

见 `docs/rule-registry.md`（由 survey-specs / survey-template 的发现整理；每条含规则 ID、对象、行为、来源/类别、可自动判定程度、默认级别、正反例、测试）。

## 5. 依赖选择与验证

详见 `docs/decisions/001-工具链.md`、`003-公式后端链.md`；本机验证记录见 `docs/work-log.md`（2026-12-20 18:10）。

| 关注点 | 选择 | 已验证 |
|---|---|---|
| Markdown 解析 | markdown-it-py 4.4（CommonMark）+ mdit-py-plugins 0.8（dollarmath）+ 5 条自定义小规则 | ✅ 插件能力与边界已测（标题 `{#id}`、`$$…$$ {#id}`、表后题注需自定义） |
| DOCX 生成 | python-docx 1.2 + lxml 6.2 | ✅ |
| 公式 | latex2mathml 3.81 → Office XSL（首选）/ pandoc 3.9（跨平台兜底） | ✅ 两条链均出 OMML；`aligned`/`\widehat`/`\tag` 的坑已记录 |
| PDF 检查 | pdfplumber 0.11 + pypdf 7.4 | ✅ 可取字体名/坐标 |
| 渲染后端 | Word COM（pywin32 312，可选）/ LibreOffice headless（可选，标注） | ✅ 均在本机跑通 |
| SVG → PNG | resvg-py 0.5（abi3 wheel，候选；阶段 4 定） | ⏳ |
| 配置 | TOML（tomllib / tomli-w） | ✅ |

## 6. 两套最小验证样例（证明通用性，全部合成、无私有内容）

| | 样例 A | 样例 B |
|---|---|---|
| 主题 | **设备验收报告**（中文） | **Sensor Calibration Report**（英文） |
| 结构 | 封面(meta) → 摘要 → 目录 → 正文 3 章（概述 / 验收方法 / 结果与结论）→ 参考文献 → 附录 A（记录表） | 正文 2 章（无封面、无摘要、无参考文献）→ 附录；页码连续不重启 |
| profile | `zh-technical-report`（基线） | `en-technical-report`（英文变体：Fig./Table、无中文标点规则、千分位规则不同） |
| 模板 | 合成模板 A：A4、上下 25.4/左右 20 mm… 宋体/黑体/Times New Roman、三线表 | 合成模板 B：Letter、Calibri/Cambria、不同标题字体与行距、带列表样式 |
| 图 | 1 张 SVG 线图（原生嵌入）+ 1 张 PNG（栅格）+ 1 个图组 | 1 张 SVG（按策略转 PNG）+ 1 张 PNG |
| 表 | 2 张三线表（含右对齐数字列） | 1 张 |
| 公式 | ≥6 条（行内 + 独立含编号、矩阵、cases） | ≥3 条 |
| 交叉引用 | 图/表/式/节 各 ≥1 | 图/表/式 |
| 文献 | 3 条（期刊/专著/电子资源） | 无（证明角色可缺省） |
| 验收 | source + docx + pdf(word) | source + docx + pdf(word 或 libreoffice 标注) |

同一 wheel、同一 CLI，只换 `document.toml` 指向不同目录；测试断言两项目产物互不污染、核心源码无任何路径/术语硬编码。

## 7. 里程碑（与任务树一致）

| 阶段 | 过关证据 | 状态 |
|---|---|---|
| 0 只读勘察 | 本报告 + 规则登记草表 + 依赖验证 + 两套样例定义 | 进行中 |
| 1 独立包与规范骨架 | 无 DigitalTwin 的目录可 `uv run docxmgr init` 合成项目；schema/markdown-spec/authoring-guide/error-codes 齐全 | 未开始 |
| 2 最小生成闭环 | 样例 A/B 出 DOCX，含标题/表/图/公式/交叉引用；Word 渲染核对 | 未开始 |
| 3 格式检查器与规则库 | 历史 bug 回归集绿；lint 有位置、JSON/文本输出；三级验收分开报告 | 未开始 |
| 4 资源清单与 LFS | 缺对象/缺转码失败模拟；两项目互不污染 | 未开始 |
| 5 Word 审阅与归档 | 基线登记、修订/批注分离、三方核对 dry-run；历史来稿实证 | 未开始 |
| 6 DigitalTwin 试点 | 只读适配、先一章后整份；真实 DOCX/PDF 与差异报告 | 未开始 |

## 8. 需确认问题

见 `docs/open-questions.md`。
