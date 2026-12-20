# 阶段 3：格式检查器与规则库 — 过关报告

> 状态：**完成**（2026-12-20，tag `stage-3`）。本节只陈述可复核的证据；每个数字都能用下面的命令在本机重现。
> 设计依据：ADR 005（三级验收与后端标注）、ADR 006（配置与诊断模型）、ADR 007（来稿回收三通道）。
> 过程记录：`docs/work-log.md` 2026-12-20 20:20 / 20:40 / 21:05 / 22:10 / 22:35 / 22:55 各节。

## 1. 任务书的过关标准与对应证据

任务书原文（`docs/brief.md` 里程碑 3）："实现确定性规则、测试、构建与实际渲染验证；整理普通规则与项目覆盖。**历史空行/题注类回归可证，错误有位置，格式和版式分层**。"

| 标准 | 证据 | 命令 |
|---|---|---|
| 历史 bug 回归集绿 | 8 条金样全绿，对应阶段 0 勘察出的旧实现缺陷 #6/#7/#9/#10 + 编号稳定性 | `uv run pytest tests/test_historical_regressions.py -q` |
| 错误有位置 | **三级各有各的坐标**：源稿级 `file:line`（全部 fixture 的 51 条 lint 诊断 0 条无行号）；产物级 `docx:word/document.xml#/w:p[21]`、`docx:word/styles.xml#/w:style[…]`；渲染级 `pdf:page3`。verify 的 21 条规则以前全是 `<no location>`。两条元测试守住 | `uv run pytest -k "line_number or carry_line or has_a_location" -q` |
| 不出现假的"已验" | 渲染失败 + 旧 PDF 在场 → pdf 不进"已验证"、未验证项带真实原因、`--require pdf…` 与 `--strict` 退出 1；缺 `pypdfium2` 同样不放行；后端只来自事实（本次渲染或指纹对得上、且自认是这一份 PDF 的构建记录），不来自用户的 `--backend`。7 条回归测试，不需要真实后端 | `uv run pytest tests/test_verify_stale_pdf.py -q` |
| 性能记录拆分（`brief.md:97`） | 五段分别计时：解析 / 素材 / 生成 / 写出 / 验收。样例 A 实测 `解析 18.9 · 素材 5.6 · 生成 669.7 · 写出 7066.9 ms`——**91% 在 Word 渲染**，解析只占 0.2% | `uv run docxmgr --debug -C examples/acceptance-report build --pdf` |
| JSON / 文本 / GitHub 输出 | `--format json` 每条带 `rule_id` / `severity` / `location` / `expected` / `suggestion`；`github` 对源稿级产出可点击的 `file=,line=` 注解 | `uv run docxmgr --format json -C <项目> lint` |
| 格式和版式分层 | source（lint）/ docx（OOXML）/ pdf（已知后端）三级分开报告，不互相替代，**输出按此顺序**；始终有"未验证项"栏 | `uv run docxmgr -C examples/acceptance-report verify --levels source,docx,pdf --backend word` |
| 实现确定性规则、测试 | 155 条登记：**105 active** / 50 planned；active 且可自动修 15 条，与 `--fix` 实现一一对应（元测试） | `uv run docxmgr rules list` |
| 构建与实际渲染验证 | 两样例三级 verify 0 error（Word 后端，11 / 4 页）；4 个 `word` 标记测试 | `uv run pytest -m word` |
| 整理普通规则与项目覆盖 | 三层决议可解释到行：核心默认 → `profile:…:224` → `project:…document.toml:44` | `uv run docxmgr -C <项目> rules explain <RULE>` |

## 2. 交付物

| 块 | 文件 | 说明 |
|---|---|---|
| 源稿级检查器 | `src/docxmgr/lint.py`、`commands/lint.py` | 默认只报告不改字（H8）；`--fix` 只做确定性修订、先给 diff |
| 三级验收 | `src/docxmgr/verify.py`、`commands/verify.py` | `--levels`、`--build`、`--pdf`、`--backend`、`--require LEVEL[:BACKEND]`、`--strict` |
| 规则库 | `rules_builtin.py`（+ 内置两 profile 的 `[rules]`） | `AREA/NAME` ID、级别、`fixable`、`category`、`layer`、`since`、状态 |
| 历史回归 | `tests/test_historical_regressions.py` | 8 条，每条注明旧实现犯过什么 |
| 规则目录 | `docs/error-codes.md`（生成产物）、`docs/rule-registry.md` | 退出码总表 + 155 条规则 |

## 3. 规则库分区

| 区域 | active | planned | 说明 |
|---|---|---|---|
| CFG | 16 | 0 | 配置与清单（TOOL，不可关闭） |
| MD | 20 | 1 | 受限 Markdown 方言 |
| STRUCT | 12 | 5 | 结构：标题层级、ID、题注归属、表格列数 |
| XREF | 3 | 4 | 交叉引用 |
| MATH | 5 | 1 | 公式 |
| TEXT | 14 | 9 | 文字规范；机械性 8 条来自阶段 0 旧实现 `clean_spaces()` |
| ASSET | 9 | 8 | 资源（缺对象/LFS 的失败模拟留阶段 4） |
| DOCX | 17 | 2 | 产物级 OOXML 结构 |
| PDF | 6 | 4 | 渲染级（需已知后端） |
| BIB | 3 | 5 | 参考文献 |
| ENV | 0 | 3 | 环境（`ENV/*` 由 verify 的"未验证项"栏承担） |
| REVIEW | 0 | 8 | 审阅回收（阶段 5） |
| **合计** | **105** | **50** | active 按类别：TOOL 89 / TEAM 10 / TEMPLATE 5 / LEGACY 1 |

`planned` 不是"没写"，是**诚实地标出还没接上触发点**：`rules list` 不会把它们当能报的规则展示，`test_rule_registry_integrity` 保证"代码能触发的一定已登记且 active"，反过来不乱标。

## 4. lint 覆盖（36 + 8 条）

| 类 | 规则 | 位置 |
|---|---|---|
| 词法 | `MD/TAB`、`MD/INDENTED-BLOCK`、`MD/UNSUPPORTED-{HR,STRIKE,FOOTNOTE,ENTITY,HARD-BREAK,REF-IMAGE,REF-DEF}`、`MD/UNKNOWN-EXTENSION`、`MD/LEGACY-EMBED`、`MATH/TAG-NOT-ALLOWED`、`TEXT/TRAILING-SPACE` | 行:列 |
| 文件事实 | `MD/BOM`、`MD/CRLF`、`MD/FILE-NOT-IN-MANIFEST` | 行 1 |
| 标题 | `MD/EMPTY-HEADING`、`MD/HEADING-NUMBER-HANDWRITTEN`、`STRUCT/HEADING-DEPTH`、`STRUCT/HEADING-SKIP`、`STRUCT/ID-MALFORMED` | 行 |
| 行内 | `TEXT/QUOTE-STRAIGHT`、`TEXT/SPACE-ZH-EN`、`TEXT/PUNCT-FULLWIDTH`、`TEXT/DOUBLE-SPACE`、`XREF/LITERAL-REF`、`TEXT/PLACEHOLDER-TEXT` | 段首行 |
| 机械性 | `TEXT/DASH`、`TEXT/ELLIPSIS`、`TEXT/RANGE-TILDE`、`TEXT/SPACE-UNIT`、`TEXT/NUMBER-GROUPING`、`TEXT/CAPTION-SPACING`、`TEXT/PARA-LENGTH`、`TEXT/HARD-WRAP` | 段首行（每段一次） |
| 图 | `STRUCT/FIG-WITHOUT-CAPTION`、`STRUCT/FIG-CAPTION-BOTH`、`STRUCT/FIG-GROUP-WITHOUT-CAPTION`、`STRUCT/FIG-BAD-WIDTH`、`STRUCT/IMAGE-IN-TABLE` | 行 |
| 表 | `STRUCT/TABLE-COLUMN-COUNT`（数源行管道数）、`STRUCT/TABLE-NO-HEADER`、`STRUCT/CAPTION-DETACHED` | 行 |
| 公式 | `MATH/EMPTY`、`MATH/ENV-FALLBACK` | 行 |
| 编号/引用 | `XREF/UNRESOLVED`、`XREF/UNKNOWN-KIND`、`STRUCT/DUP-ID` | 行 |

28 个 invalid fixture **全部命中目标规则且无误触发**；valid fixture 0 error；两套样例 0 诊断。

## 5. `--fix`（H8）

- **只做确定性修订**，先给 unified diff（`--dry-run` 不写文件）。
- **保护区**：围栏代码块、`$$` 块（块内只删 `\tag`）、行内 `$…$`、链接与图片路径、行内代码、单行与多行注释、**属性块 `{#id width=600px}`**。
- 真修后**重新 lint**，报告剩下的（用户要的是"修完还剩什么"）；有剩余 error → 退出 1。
- **报与修一致**：`lint` 报的位置 = `--fix` 能修的位置。`\tag` 只在 `$$` 块内报也只在块内修。
- 退出码分层：配置类 error（`CFG/*`、`ENV/*`）→ **3**（配置没弄对，检查结果不可信）；内容类 → 1。

## 6. 阶段 3 期间实测抓到并修的缺陷

全部有回归测试。"发现方式"一栏说明工具链在自查——verify 首跑就在"已通过渲染核对"的产物上抓出真问题。

| # | 缺陷 | 根因 | 发现方式 |
|---|---|---|---|
| 1 | 关键词段落用直接格式 `w:b` | `**关键词**` 是 `Emph`，`join(n.text)` 漏掉 → 没识别成 keywords 段 | verify 首跑 |
| 2 | 引用上标写直接 `vertAlign` | `r.font.superscript = True` | verify 首跑 |
| 3 | 引用块 `> …` 里的行内内容从不检查 | `_inlines_of` 漏了 `Quote` | verify 首跑（OMML 12≠11） |
| 4 | `表格 + 空行 + : 题注` 被错误附着 | `_caption_rule` 没检查题注行是否紧贴表格 | lint fixture |
| 5 | 列数检查永远相等 | markdown-it 静默截断/补齐单元格 | lint fixture |
| 6 | 7 条被代码引用但从未登记的规则（触发即 `KeyError` → 退出 5） | 渲染器新增诊断没同步登记 | 规则登记审计 |
| 7 | `build --strict` 崩溃；`--pdf` 无后端仍退出 0 | `Collector` 无 `has_warn`；要求的产物未交付 | 子代理实跑 |
| 8 | `--fix` 把 `{width=600px}` 改成 `600 px` → 解析成 600 **mm** | 属性块不在保护区；且 lint 没报它 | 子代理实跑 |
| 9 | `RANGE-TILDE` 漏报但 `--fix` 照改；长数字紧贴汉字漏报 | **Python 的 `\w` 匹配汉字**，后顾断言把"范围120-130"拒掉 | 子代理实跑 |
| 10 | `HARD-WRAP` 同一段报两条 | 段落级判定按文本节点调用 | 子代理实跑 |
| 11 | `NUMBER_UNIT` 对多位数零匹配 | `\d` 只配最后一位，前一位必是数字 | 写测试 |
| 12 | `XREF/LITERAL-REF` 等一批规则没有行号；`refs` 的行号一直是占位 0 | 两处悄悄降级成文件级位置 | 准备收口证据时 |
| 13 | `assets.toml` / `references.toml` 格式错崩溃退出 5 | schema 已报错仍继续解析 | 写测试 |
| 14 | `\tag` 一处都删不掉，而规则标 fixable | `$$` 行在 FIXES 之前就被跳过 | 子代理实跑 |
| 15 | 项目覆盖的来源只到文件 | 只拼了文件名 | 准备收口证据时 |
| 16 | **verify 的 21 条规则诊断全是 `<no location>`** | `verify.py` 从不构造 `Location`；lint 侧的位置元测试覆盖不到产物级 | 子代理实跑 `--format github` |
| 17 | PDF 级诊断排到 DOCX 级**前面** | `Collector.sorted()` 把 `part` 与 `page` 当两个独立维度，PDF 的 `part` 为空排最前 | 修 #16 时实跑 |
| 18 | 规则描述里写着"如'课题组'" | 文案把某个团队的用词偏好带进通用包；H5/H6 以前只靠手工扫、且只扫 fixtures | H6 扫描 |
| 19 | **渲染失败时把旧 PDF 报成"已验证"，还标成用户要求的后端**；`--require pdf:X` 与 `--strict` 都放行 | 把"文件存在"当成"本次生成"（H9 保证旧产物还在），又把用户的 `--backend` 当成来源声明（那是意图不是事实）；`build_project` 自己吞掉 `RenderBackendError`，verify 里的 `except` 永远走不到 | 子代理实跑 |
| 20 | **`build.json` 从来没人写**——"从记录推断后端"是死代码 | 实际是照抄 `--backend`：产物由 Word 渲染、用户写 libreoffice，报告就写 libreoffice | 修 #19 时读代码 |
| 21 | **改稿后只 `build` 不带 `--pdf`，旧 PDF 给新稿"验收通过"** | PDF 指纹对得上但 DOCX 已重新生成——PDF 对应的是旧版面。只核 PDF 不核 DOCX | 子代理读 diff 推出，实测证实 |
| 22 | **缺 `pypdfium2` 时 `--require pdf:word` 与 `--strict` 照样放行** | 先 `ran.append("pdf")` 再调 `verify_pdf`，导入失败时 "pdf" 已留在 ran 里——报告既写"已验证 pdf"又写"未验证" | 子代理最终一轮实跑 |
| 23 | `--docx` 指到别处、`--pdf-file` 指向有记录的 PDF 时误报"未知来源" | 记录只按 `docx_path` 找，可记录描述的是**这一份** PDF | 子代理最终一轮实跑 |
| 24 | 什么都没验却打印"已验证级别：（无）（后端 word，None 页）" | 后缀只看 `backend` 非空，不看 `ran` 里有没有 pdf | 修 #22 时实跑 |
| 25 | **`build.json` 里的 `write` 段恒为 0.0**——而那恰是最贵的一段 | 记录写在 `try` 体内、计时结算在它之后：写记录时还没计时 | 做性能计时时的实跑数字不对 |
| 26 | **性能计时拆分（任务书明列）完全没做** | 对账任务树时才发现：`src/` 里一处计时代码都没有，报告与 work-log 也没交代 | 划任务树时对账 |

### #19–24：验收工具不能撒谎（ADR 005）

这是阶段 3 抓到的最严重一类缺陷，值得单独说。ADR 005 的承诺是"缺 Office 时不会出现'PDF 已验'的字样"；而修复前的实际行为是：**一份由 Word 渲染的旧 PDF，冒充成 LibreOffice 的产物通过了验收**，同一份报告的"未验证项"里还写着"PDF 渲染（无可用后端）"，退出 0。

根因是把三件不同的事混为一谈：

| 事实 | 以前的取法 | 错在哪 |
|---|---|---|
| 文件是否存在 | `pdf_path.is_file()` | H9 保证失败时旧产物原样留着，所以它**几乎永远为真** |
| 本次是否真的渲染 | （没问） | 权威信号是 `result.pdf_path is None` |
| 谁渲染的 | 用户的 `--backend` | 那是**意图**；事实只有两个来源：本次渲染、构建时写下的记录 |

修法：`--build` 时只认本次构建的事实；`build --pdf` 成功后真正写出 `build/<id>.build.json`（后端、页数、DOCX 与 PDF 的 sha256）；不带 `--build` 时后端只从这份记录读，且 **PDF 与 DOCX 两个指纹都对上**才采信；三级检查**成功了才记进 `ran`**。五处关键守门都做过反向验证（撤掉对应修复恰好各自变红），且不需要真实的 Word / LibreOffice。

修 #23 时我自己引入了一个**反向**的洞并当场堵上：记录改为"先按 PDF 的位置找、再看 DOCX 旁边的"之后，把 PDF 复制到别处，它能借默认位置那份记录的 `pdf_sha256`（内容相同）通过验收。补上"**候选记录必须自认是这一份 PDF**"（记录里的 `pdf` 路径与眼前这份是同一个文件）。这是有意的规则：记录描述的是"那一份"，不是"长这样的任意一份"。

**教训**：两个各自正确的原则撞在一起时（H9 保留旧产物、ADR 005 诚实标注），要看清它们各自守护的是什么，而不是让一个去迁就另一个。这里 H9 守护的是"失败不毁掉好产物"，不是"旧产物可以冒充新产物"。

### #25–26：性能计时拆成五段

任务书 `brief.md:97` 明列"性能记录拆分解析、素材、生成、渲染与验收，不只看总时长"，这一条我漏做了——直到对账任务树、逐条核实才发现（`src/` 里一处计时代码都没有）。补上后样例 A 实测：

```
耗时：解析 18.9 · 素材 5.6 · 生成 669.7 · 写出 7066.9 · 验收 101.3 ms（共 7761.1）
```

**91% 的时间在"写出"段（Word COM 启动 + 渲染 PDF）**，解析只占 0.2%。这就是"不只看总时长"的意义：要提速该动渲染，不是解析器。

实现要点（`src/docxmgr/timing.py`）：五个固定段名；素材嵌在生成里面，报告时从"生成"里扣掉，让五段之和 ≈ 总时长；计时器不吞业务异常。落点是 `build.json` 的 `timings_ms`、`build`/`verify` 的 JSON 输出、`--debug` 的一行。

**教训**：任务书里每一句"要做 X"都要在收口时**逐条对回任务树**，不能只凭印象觉得"做完了"。

### 一次方向性错误（已回退）

加 `SPACE-UNIT` 时把 `℃` 硬编码进"不留空格"组，把示例 A 的 `25 ℃` 当违规改成 `25℃`。**事实来源是 profile 与阶段 0 旧实现规则 11**：数字与 `℃`/`°C` 之间**留**一个空格，与 `%`/`°` 相反。教训：规则的方向要回到登记来源核对，不能凭直觉——这正是 rule-registry 存在的理由。

## 7. 决策留档

- **规则能触发的必须已登记且 active**（`test_rule_registry_integrity`）。曾出现代码引用了未登记的规则，触发即崩溃；`rules list` 也曾对用户撒谎（标 planned 实则能报）。
- **标 `fixable` 就必须有 `--fix` 实现**（元测试）。`MD/LEGACY-EMBED` 改写需要题注文字与稳定 ID，无法从路径确定 → 标不可自动修。
- **随 profile 变化的修订不能写死**（H6）：单位间距的 `--fix` 按 profile `[text]` 的三组单位生成，不写进静态表。
- **段落级判定每段只判一次**，不按文本节点。
- **H5/H6 由测试守住整个发布面**：扫 `src/` + `examples/` + `tests/`。范围按实测划定——`uv build` 出的 wheel 只有 `docxmgr/`，`docs/` 不进。
- **验收证据必须来自事实，不来自意图**（#19–21）：`--backend` 只在 `--build` 时是"用谁渲染"；不带 `--build` 时它不构成来源声明。不带 `--build` 想验现成 PDF，只能靠生成它的那次 `build` 留下的记录，且 PDF 与 DOCX 指纹都要对上；手工放入或换过的一律按未知来源处理。

## 8. 已知限制（诚实标注）

| 限制 | 影响 | 处理 |
|---|---|---|
| 判断性规则（`TEXT/REVIEW-ONLY`、`VAGUE-WORDS`、`EMPTY-PHRASE`、`TERM-*`、`PERSON`、`ABBREV-FIRST-USE`）仍 planned | 术语统一、缩写首现、人称这些需要项目词表或只能产审阅意见 | 词表由项目 `overrides` 提供（H6）；阶段 3 后续或阶段 5 接 |
| PDF 级 `CAPTION-SEPARATED`、`EQUATION-SPLIT`、`TABLE-SPLIT`、`OUT-OF-MARGIN` 仍 planned | 版面级缺陷只查了空白页、孤标题、字体回退 | 需 pdfplumber 等价能力核对（阶段 0 已验证可行） |
| `.docx` 目录为占位 | 交付 `.docx` 前需在 Word 里 Ctrl+A → F9 | 设计决定：不把 Word 刷新后的域写回（会重写样式表） |
| CI 托管 runner 无桌面版 Word | `word-render` 作业在托管 runner 上整模块 skip | 需 self-hosted runner |
| GitHub 托管 Linux runner 不装 Word | `ENV/*` 三条规则无触发点 | 由 verify 的"未验证项"栏承担 |

## 9. 下一阶段入口

阶段 4（资源清单与 LFS）：`ASSET/*` 8 条 planned 的失败模拟（缺对象 / 缺转码 / LFS 指针）、两项目互不污染；`docxmgr assets list/check/deps`。
