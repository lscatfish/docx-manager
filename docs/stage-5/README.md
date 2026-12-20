# 阶段 5：Word 审阅与归档 — 过关报告

> 2026-12-21。tag `stage-4`（`9ae59da`）之后 14 个提交、26 文件 +3514/−30（`src/` +1786，`tests/` +1280，`docs/` +434）。
> 测试 **260 passed** + 4（需要 Word，`-m word`）。规则 157 条：120 active / 37 planned。
> 任务书原文见 [`docs/brief.md`](../brief.md) 第 99–106 行。

## 1. 任务书的过关标准与对应证据

| 任务书要求（brief.md） | 做法 | 证据 |
|---|---|---|
| 审阅稿绑定 baseline ID、源 commit、模板版本、锚点（:99） | `review export` → `review/bl-<sha12>/baseline.json`：每个 .md/.toml 的 sha256 + git commit/dirty、模板 sha256、产物 sha256/页数、锚点表（稳定 ID → 书签名）、段落表（A） | `tests/test_review.py` 5 条；[cli.md §13](../cli.md#13-docxmgr-review审阅稿导出与来稿回收) |
| 来稿原件单独归档，可查到对应的发出版本（:101） | `review import`：原件**逐字节**复制到 `review/inbox/in-<sha12>/original.docx`（按内容寻址，不覆写）+ `incoming.json`；按锚点命中数关联基线 | 7 份真实来稿实证 [empirical.md](empirical.md)：7/7 逐字节相同 |
| 读出批注和修订，分开登记；同处删旧插新识别为替换；纯样式修订可见不采纳；批注不是替换命令（:103） | `src/docxmgr/review/reader.py`：按段落遍历，`kind` = replace / insert / delete / para_merge / format / comment_only / unparseable；批注从 `comments.xml` 读、只进 `comments` 不进 `ops` | `tests/test_review_reader.py` 8 条；8 份真实来稿 ins/del/批注数与阶段 0 勘察全部一致 |
| 复杂移动、表格结构、公式、嵌入对象标待人工并留证据（:103） | `moveFrom/moveTo`、`cellIns/cellDel/cellMerge/tblPrChange/trPrChange/tcPrChange/sectPrChange/tblGridChange/numberingChange` → `unparseable`，证据保留在 `deleted/inserted/context` | 夹具含 move + cellMerge 两例；反向验证 2 处 |
| 三方比较 A/B/C；不同段 → 候选；同段 → 冲突列 A/B/C；没有可靠基线或锚点 → 待处理不猜段（:104） | `src/docxmgr/review/threeway.py`；`review compare` | `tests/test_review_threeway.py` 19 条 |
| 默认 dry-run；显式应用只改批准条目，再 lint、build 留差异；不删旧版、不覆写（:105） | `review apply`：无 `--approve` 是 dry-run；非候选被批准整批拒绝；应用前备份、后 lint+build、失败回滚；`review list` / `review rollback` | `tests/test_review_threeway.py` 里 apply / list / rollback 相关 7 条；反向验证 7 处 |
| 脱敏小样例测试 7 种情形 + 一个历史来稿本地实证，不入包（:106） | 7 种全覆盖；7 份历史来稿走完整流程，只读，记录只有计数与哈希前缀 | `docs/stage-5/empirical.md` |

## 2. 交付物

**核心包** `src/docxmgr/review/`：`reader.py`（读取器）、`threeway.py`（三方比较）、`apply.py`（应用）；
`src/docxmgr/commands/review.py`：六个子命令。

```console
uv run docxmgr review export                      # 登记基线
uv run docxmgr review import  <来稿.docx>          # 归档 + 核对表（不改正文）
uv run docxmgr review compare <in-…> [--out x.json] [--strict]
uv run docxmgr review apply   <in-…> [--approve N…]   # 不带 --approve 是 dry-run
uv run docxmgr review list                        # 基线 / 来稿 / 应用记录
uv run docxmgr review rollback <applied-id>
```

完整转录见 [cli.md §13.4](../cli.md#134-实跑)。

**合成夹具**（不碰真实内容）：`tests/fixtures/revisions_fixture.py`（9 种段落形态的最小 docx）、
`tests/fixtures/incoming_fixture.py`（在本项目 build 出的 docx 上注入修订 / 批注，书签是 `_Ref_*`）。

**文档**：[survey-revisions.md](survey-revisions.md)（真实来稿 XML 结构，脱敏）、[empirical.md](empirical.md)、[cli.md §13](../cli.md#13-docxmgr-review审阅稿导出与来稿回收)、
[open-questions Q25–Q27](../open-questions.md)。

## 3. 设计输入：先看真实来稿，再写代码

动笔前只读探针看了真实来稿的修订 / 批注 XML（[survey-revisions.md](survey-revisions.md)）。三处凭记忆会写错的：

1. **替换以段落为单位判。** "del 紧跟 ins"只匹配到 7/39——多数替换在同一段落里，del 与 ins 隔着书签或 run。
2. **自闭合 `<w:del/>`（在 `pPr/rPr` 里）= 段落标记被删 = 与下一段合并**，v104 有 7 个，只配对 ins/del 会漏。
3. **`w:initials` 含真名**（探针输出露过一次，留档时去掉）。作者分布在四处，输出只给代号。

另两条实测：表格里的修订不能一概标待人工（v111 有 11 段单元格内文字替换，收窄为只标结构类后归零）；
历史来稿的书签是旧构建器的 `_Toc…`，对不上 `_Ref_*`——读取器如实给 `None`，映射属适配层（H6）。

## 4. 规则库变化

| 规则 | 状态 | 由谁发 |
|---|---|---|
| `REVIEW/ANCHOR-MISSING` `REVIEW/VERSION-UNKNOWN` `REVIEW/CONFLICT` `REVIEW/UNPARSED-REVISION` `REVIEW/FORMAT-ONLY-REVISION` `REVIEW/COMMENT-NOT-APPLIED` | planned → **active** | `review compare`、`review apply`（dry-run） |
| `REVIEW/ANCHOR-SHIFTED` `REVIEW/BASELINE-MISMATCH` `TEXT/REVIEW-ONLY` `ASSET/REPLACED-IN-REVIEW` | 仍 planned | 本阶段不产出，不假装有 |

114 → 120 active，43 → 37 planned。compare / apply 默认退出 0（核对表是产出），`--strict` 才让 error 级退出 1（Q27）。

## 5. 本阶段实测抓到并修的缺陷

全部先由测试或实跑抓到，再修，再反向验证。

| # | 缺陷 | 怎么抓到的 | 修法 |
|---|---|---|---|
| 1 | 仓库级 `**/review/` 把源码目录 `src/docxmgr/review/` 也忽略了；提交里只有测试没有读取器 | 干净检出跑测试 | 规则收窄；AGENTS §6 加"git add 报 ignored 要停下来看" |
| 2 | 测试夹具用 `.scratch/`，干净检出里没有 | worktree 干净检出 | 改用 pytest `tmp_path` |
| 3 | 图 / 表的书签也"延续"，后面的正文全归给最近的图 | 夹具实跑 | 节书签延续；其它只管自己那段 |
| 4 | 表格里任何修订都标待人工（过宽） | 真实来稿 v111：11 段待人工 | 只标结构类；结构修订挂在 `tcPr/trPr/tblPr` 上，按 holder 的第一段登记 |
| 5 | 新增一段被当"在 C 里找 A（空串）"误判冲突 | 实跑核对表 | 插入段单独裁决：节首 / 段后两种定位 |
| 6 | 夹具替换形态不真实（整段原文在普通 run，del/ins 跟在后面） | A 文本被拼成"原文+删除文字" | 夹具重写：被替换文字在 `<w:del>` 里 |
| 7 | 基线 `current/stale` 比产物 docx 的 sha——产物嵌了日期，同一份源稿两次 build 的 sha 都不同 | 全套里偶尔红、单独跑绿 | 改成比基线登记的每个源文件 sha256 |
| 8 | **`apply` 把用户源稿的换行风格改掉**（Windows 上 `read_text`/`write_text` 一来一回 LF → CRLF） | 第 7 条追查时发现 | `read_source` / `write_source`：读时保留原始换行、记下风格，写回按原风格 |
| 9 | `apply` 的 dry-run 只列候选，编号有洞；批准了一条看不见的第 2 条被拒 | 生成文档转录时 | dry-run 列全部条目并占住编号，非候选注明原因 |
| 10 | 插入段冲突的诊断硬套 A/B/C 模板，A 是空的 | 读转录 | 用 item 的 advice |
| 11 | 回滚后没重跑 build，`build/` 留着应用后的 docx | 实跑 list | 回滚后重跑 build |
| 12 | "按名排序后 [0] 是 incoming"碰巧过了两次（归档目录名是 `in-<sha>`，顺序随机） | 夹具改动后红 | 按 sha 找目录 |

另有三次**反向验证撤错地方**（撤 `anchored` 的半句、撤 `if not original.exists()`、撤 `if kind == "format"` 的分支而夹具没有格式修订）——都没红，追下去都是**测试的盲区**，补了有检验力的断言后才红。教训与 AGENTS §6"断言先问它失败得了吗"同一条。

## 6. 决策留档

- 读取器只认 `word/document.xml` + `word/comments.xml` 的标准元素（WPS 往返会改写目录结构）。
- 同段有 del 有 ins = 替换；只 del = 删除；只 ins = 插入；自闭合 del = 段落合并。
- A 在 C 里的对应：先找归一化后相等的（去空白 / NFKC / 小写），找不到在同锚点下找最像的（≥ 0.6）作 C。
- 归档与基线都按内容寻址（sha256 前 12 位），同一份只归一次、不覆写。
- 新增段紧跟在来稿也改过的段后面 → 保守判冲突（Q26）。
- `versions` 不单独设命令，职责由 `review list` / `rollback` 承担（Q25）。

## 7. 已知限制（诚实标注）

- **工具做的是可审计提取，不是无损合并。** 冲突、待处理、待人工的条目不替人决定；apply 只应用候选。
- **历史来稿对不上本项目锚点**（旧书签体系）：7 份实证全部 `unresolved`。能对上锚点的路径只由合成样例覆盖；真实的"把 v104 的批注回收进本项目"要等适配层（阶段 6）。
- 读取器不覆盖 WPS 私有扩展、脚注 / 尾注 / 文本框里的修订（阶段 0 勘察的 9 份里没见到）。
- 公式、嵌入对象的修订没有专门处理（归到待人工的只有移动与表格结构类；公式内的修订形态没样本）。
- `import` 的核对表会打印删了什么 / 加了什么（那是功能），所以**屏幕输出含正文片段**；作者信息不带。
- 没有"批注已处理"的登记：批注的未采纳理由只显示在核对表里，不回写。

## 8. 下一阶段入口

- 阶段 6：适配层——旧书签体系（`_Toc…`）到稳定 ID 的映射，让历史来稿能走 `anchored` 路径（[open-questions](../open-questions.md)）。
- Q25（`versions` 别名）、Q26（新增段跟随前一条）待用户确认。
