# 工作日志（最新在最上）

> 每完成一件事就写一条。格式：**时间 — 做了什么 / 证据 / 下一步**。
> 上下文压缩后从顶部读起即可恢复状态。任务树见 `timeline_read`（tree-01e0482b3c731920）。

---

## 2026-12-20 18:10 — 用户指示：子代理并发降到 3；依赖可行性验证完成

**用户指示（已派出的 6 个不动）**：之后子代理并发上限 3 → 写入 AGENTS.md H13。

**s0-deps 亲自验证（脚本在 `.scratch/s0-deps/`，结论可复现）**

| 验证项 | 结果 |
|---|---|
| 公式链 latex2mathml 3.81 → Office `MML2OMML.XSL`（`C:\Program Files\Microsoft Office\root\Office16\`，194KB）→ OMML | lxml 6.2.1 / Py3.14 下可用。`\frac \sum \sqrt matrix cases \left[ \right] \le \circ \mathbf` 正常；**`aligned` 直接失败**（latex2mathml 吐出未转义 `&`），**`\widehat` 有残留**（得到 `limUpp`）→ 旧工具的预处理表（aligned→matrix、widehat→hat）确有必要，归入"核心 LaTeX 归一化（环境回退）"；`\tag{}` 会被当成上标正文 → 必须在解析层剥离并当公式编号。 |
| pandoc 3.9 兜底 | `pandoc -f markdown+tex_math_dollars -t docx` 产出 `m:oMathPara/m:oMath`，可作无 Office 环境的跨平台后端（外部可选依赖，不打包）。 |
| markdown-it-py 4.4 + mdit-py-plugins 0.8 | `front_matter`（仅 YAML）、`dollarmath`（支持 `allow_labels` 即 `$$…$$ (label)`）、`attrs`（**只能跟在 image/code_inline/link_close/span_close 后，不支持标题文本后的 `{#id}`**）、`attrs_block`（块属性行在块**上方**）、`footnote`、`anchors`、`container`、`colon_fence`、`myst_*` 等。→ 标题 ID 要么自己写后处理（解析标题末尾 `{#id}`），要么用块属性行。`$$ … $$ {#eq:x}` 不被 dollarmath 识别 → 需自定义块规则或用 `(label)` 形式。表格题注 `: 文本` 是普通段落 → 需自定义"表后题注"规则。 |
| Word COM（pywin32 312，cp314 wheel 有） | 打开/更新域/重分页/`ComputeStatistics(2)` 得页数/SaveAs/ExportAsFixedFormat(17) 全通，单次往返 3.4 s。 |
| LibreOffice headless | `soffice --headless --norestore --convert-to pdf` 可用，2.3 s；仅作"标注后端"，不替代 Word 验收。 |
| pdfplumber 0.11.11 | `page.chars[].fontname` 可取字体名（子集前缀 `BCDEEE+`），可做空白页/字体/越界检查。 |
| PyPI 可用性 | `resvg-py 0.5.0` 有 `cp310-abi3-win_amd64` wheel（SVG→PNG 候选，Rust resvg）；`cairosvg`/`svglib` 无 Windows wheel（弃）；`mathml2omml 0.0.2` 太不成熟（弃）；`pymupdf 2.3` abi3 可用但 AGPL（不引入）。 |

**观察**：python-docx 默认模板未设 eastAsia 字体，Word 导出 PDF 时中文回退到 MS Mincho/Microsoft YaHei —— 印证"必须由排版基准模板 + 显式 eastAsia 字体控制"。

**下一步**：等 6 份 survey 回收 → 抽查 → 写阶段 0 汇总。

---

## 2026-12-20 17:55 — 会话启动、环境就绪、阶段 0 开工

**做了什么**

- 读 `AGENTS.md` 要求建立持久记忆：`AGENTS.md`（硬约束 H1–H12 + 工作流）、`docs/brief.md`（任务书原文）、`README.md`。
- git 初始化（分支 `main`，`core.autocrlf=false`），首个提交 `7236d01`。
- uv 项目：`pyproject.toml`（`docx-manager`，import/CLI 名 `docxmgr`，`requires-python >= 3.14`，构建后端 `uv_build`，`module-name = "docxmgr"`）。
- Timeline 树 `tree-01e0482b3c731920`，阶段 0–6 共 7 个组 + 约 70 个叶子任务。
- 亲自读完 tools/report 公开入口（见下"关键发现"）。

**环境证据**

| 项 | 结果 |
|---|---|
| uv | 0.12.8；`.python-version` = 3.14；解释器 CPython 3.14.7 |
| 依赖可用性（全部有 cp314 wheel） | markdown-it-py 4.4.0、mdit-py-plugins 0.8.0、python-docx 1.2.0、lxml 6.2.1、latex2mathml 3.81.1、pillow 13.0.0、pdfplumber 0.11.11、pypdf 7.4.2、tomli-w 1.2.0、pywin32 312、pytest 9.2.0、ruff 0.17.8 |
| Word | 桌面版 16.0，COM 可用（`New-Object -ComObject Word.Application` 成功） |
| LibreOffice | `C:\Program Files\LibreOffice\program\soffice.exe` 存在 |
| pandoc | 3.9.0.2（winget 安装；仅作可选外部后端，不作硬依赖） |
| git / gh | git 2.55；用户 lscatfish <196588320+lscatfish@users.noreply.github.com>；gh 已登录 lscatfish（**不推送**，H3） |

**DigitalTwin 只读勘察（关键发现，入口层）**

- `tools/report/README.md`：两条命令 `build.py --out X.docx` → `verify.py X.docx`；README:51 写"旧版 docx 删掉"——**不照搬**（任务书 §2 要求保留历史）。
- `tools/report/build.py`：`uv run` 脚本（PEP 723 依赖：python-docx, pywin32, pymupdf, pillow, latex2mathml, lxml）；流程 = `build_docx(draft)` → `DispatchEx("Word.Application")` → `insert_word_svg(doc)` → `Fields.Update()` → `TablesOfContents(1).Update()` → `format_toc` → `Sections(3)` 目录域样式复位 → `Repaginate()` → `SaveAs(FileFormat=12)` → `ExportAsFixedFormat(…, 17)`；临时目录建在输出目录旁，成功后 `replace`（**原子替换思路要保留**，但临时文件写进了交付目录）。
- `tools/report/verify.py`：四步 `verify_math → verify_spaces → verify_quotes → page_audit`，每步返回 `{规则名: 不合格数}`，退出码 0/1/2。
- `build/report_source.py`（**有未提交本地改动，绝不能覆盖**）：全部是项目硬编码——`TITLE_LINE=20`、`TOC_RIGHT`、`TOC_LEVELS`（黑体/宋体字号缩进）、`IMAGE_LIMIT_MM=(150,190)`、`PAGE_MARGIN_MM=20`、`MATH_PT=12`、`SVG_WIDTH_PT`/`FIGURE_GAP_PT`（按**文件名**特例）、`WORD_SVG`（20 个按路径白名单的原生 SVG）、`ABBREVIATIONS`、`PRODUCT_NAMES`、`MACHINES`、`ALIASES`、`DEFINITION_WINDOW=60`；`split_heading` 用正则拆编号（章号后两空格）；`chapter_paths` glob `正文/第[1-5]章_*.md` 并按文件名关键字（写作要点/参考正文/小结大纲/分工表）排除 → **应由显式清单取代**。
- `build/docx_math.py`：LaTeX → `latex2mathml.converter.convert` → MathML → **Office 自带 `MML2OMML.XSL`**（`%ProgramFiles%\Microsoft Office\root\Office16\`，Windows+Office 依赖）→ OMML；预处理表（`\tag` 去除、`aligned→matrix`、`\operatorname{wrap}`、`\widehat→\hat`、`\mathrm{d}` 双层分组、`mspace→mtext`）；失败判据：结果文本含 `\ $ _ ^` → None；`_equation` 给结构节点补 `m:ctrlPr`、给 run 设字号 `2*MATH_PT`；独立公式用**两处制表位**（版心中心居中 + 右端右对齐）放 `Tab 公式 Tab （编号）`。
- `build/table_format_config.py`：按**表头元组**硬编码列宽百分比（9 张数据表 + 3 张小结表）、`OUTER=12/INNER=6`（1/8 磅，即 1.5 磅 / 0.75 磅）、`DESCRIPTION_LIMIT=18`、`SUMMARY_WIDTH_TWIPS=9179`、`TABLE_PREVIEW_*`。

**设计含义（供阶段 1 ADR）**

1. 旧实现的可取效果：OMML 原生公式 + 制表位编号；三线表线宽；原子替换；Word COM 刷目录/页码/PDF。
2. 必须上移到 profile/项目层的东西：全部 `report_source.py` 常量、表头元组列宽、SVG 白名单、术语表、字体字号。
3. 跨平台公式：Office XSL 不可再是唯一路径 → 需要"后端链"（office-xsl → pandoc → …），待 s0-deps 验证。

**派发（并行子代理，阶段 0 勘察）**

| 子代理 | 读 | 写 |
|---|---|---|
| s0-outline | Materials/报告大纲.md、正文/、前置与附录/ | docs/stage-0/survey-outline.md |
| s0-specs | Materials/*.md（格式/用语/基线/必看/文献/培训摘录） | docs/stage-0/survey-specs.md |
| s0-template | Materials/官方通知/*（模板 docx 静态体检） | docs/stage-0/survey-template.md |
| s0-assets | Materials/图片、已有内容、交付、DOCX版本管理 | docs/stage-0/survey-assets.md |
| s0-build | tools/report/build/build_docx.py | docs/stage-0/survey-build.md |
| s0-verify | tools/report/verify/*、git 历史 | docs/stage-0/survey-verify.md |

**下一步**：汇总六份 survey → 写 `docs/stage-0/README.md`（证据表）、`docs/rule-registry.md`（草表）、`docs/decisions/00x-*.md`、里程碑；抽查子代理证据后提交；关闭阶段 0，进入阶段 1。
