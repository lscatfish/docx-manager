# docxmgr 命令行参考

> **状态：阶段 2 进行中。** `init` / `profile` / `rules` / `template` / `schema` / `lint` / `build` 已实现；
> `verify` / `assets` / `review` / `versions` 目前是**占位**——只打印一行提示并返回 0，
> 将在后续阶段实现，届时同步更新本文（见[第 11 节](#11-占位命令)）。
>
> 本文的每条命令、参数和示例输出都与代码逐条对账：`docx-manager 0.1.0`，2026-12-20。
> 规则目录与退出码总表见 [error-codes.md](error-codes.md)，持续集成见
> [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)。设计依据见 [decisions/](decisions/)：
> [ADR 004](decisions/004-DOCX渲染策略.md) 排版基准模板、
> [ADR 005](decisions/005-三级验收与后端标注.md) 三级验收与渲染后端标注、
> [ADR 006](decisions/006-配置与诊断模型.md) 配置与诊断模型（规则 ID、退出码、来源层）、
> [ADR 007](decisions/007-来稿回收三通道.md) Word 来稿回收的文本 / 格式 / 图片三通道。

## 1. 概述

`docxmgr` 是 docx-manager 的命令行入口：以 `document.toml` 为项目清单，把受限 Markdown 构建成 Word 报告，
并在源稿、DOCX、PDF 三个级别做检查。装好包（`uv sync` 或安装 wheel）后直接运行 `docxmgr`；
在仓库里用 `uv run docxmgr`，下文示例一律如此书写，并假定当前目录是仓库根目录。

| 命令 | 作用 | 状态 |
|---|---|---|
| [`init`](#4-docxmgr-init初始化项目) | 初始化新项目：骨架 + 基准模板 + `document.toml` | 已实现 |
| [`lint`](#9-docxmgr-lint源稿级检查) | 源稿级检查（默认只报告；`--fix` 做确定性修订） | 已实现 |
| [`build`](#10-docxmgr-build构建-docx-与-pdf) | Markdown → DOCX（可选 PDF） | 已实现 |
| [`verify`](#11-占位命令) | 源稿 / DOCX / PDF 三级验收 | 占位，阶段 3 |
| [`assets`](#11-占位命令) | 资源清单：list / check / deps | 占位，阶段 4 |
| [`review`](#11-占位命令) | 审阅稿导出与来稿回收 | 占位，阶段 5 |
| [`versions`](#11-占位命令) | 版本索引 | 占位，阶段 5 |
| [`profile`](#5-docxmgr-profile查看规范包) | 查看规范包：list / show / diff | 已实现 |
| [`rules`](#6-docxmgr-rules规则目录) | 规则目录：list / describe / explain / export | 已实现 |
| [`template`](#7-docxmgr-template排版基准模板) | 排版基准模板：build / check / measure / show | 已实现 |
| [`schema`](#8-docxmgr-schema配置的-json-schema) | 导出配置 JSON Schema：export / list | 已实现 |

命令行形态：

```text
docxmgr [全局选项] COMMAND [ACTION] [参数]
```

- **全局选项写在 COMMAND 之前。** argparse 不会把子命令后面的选项当成全局选项：
  `docxmgr rules explain TEXT/DASH --format json` 报 `unrecognized arguments` 并以 2 退出，
  必须写成 `docxmgr --format json rules explain TEXT/DASH`。
- 需要项目上下文的命令（`rules explain`、`template check`、`profile show` 的项目模式、`lint`、`build`、
  全部占位命令）
  用 `-C DIR` 指定项目目录；不指定时从当前目录**向上**查找清单文件，所以在项目的子目录里运行也可以。
  清单文件名是 `document.toml`（也接受 `docxmgr.toml`）。
- `profile` / `rules` / `template` / `schema` 必须带 ACTION，否则以 2 退出。
- 不带 COMMAND 时只打印帮助，退出码 0；`docxmgr --version` 打印 `docx-manager 0.1.0`。

## 2. 退出码

| 码 | 常量 | 含义 | 典型情形 |
|---|---|---|---|
| 0 | OK | 通过（可能有 warn / info） | 命令成功；`template check`、`lint` 没有 error；`build` 没有 error 且要求的 PDF 已生成 |
| 1 | DIAGNOSTICS | 存在 error 级诊断，或要求的验收级别未被验证 | `lint` 发现源稿问题（或带出项目配置的 error）；`template check` 发现 `DOCX/STYLE-MISSING` 或 `CFG/PROFILE-NOT-FOUND`；profile 加载失败；`build` 渲染时有 error（产物仍写出）、`--strict` 下有 warn，或要求了 `--pdf` 却没有可用的渲染后端 |
| 2 | USAGE | 命令行参数错误 | 未知子命令、缺必填参数、全局选项写在子命令之后、`init` 的目标已有 `document.toml` 而未加 `--force`、`build --backend` 给了合法值以外的值 |
| 3 | CONFIG | 项目 / 配置无效 | 找不到项目；规则 ID 不存在；`rules explain` 时项目配置有 error；`build` 加载项目时有 error（默认不渲染）；`lint --part` 给了不存在的部件 ID |
| 4 | ENVIRONMENT | 环境前置条件缺失（渲染后端、公式转换器、字体） | `template measure` / `template show` 的文件不存在或不是有效的 `.docx`；`build --keep-going` 时基准模板文件缺失；文件无法访问（是目录、无权限） |
| 5 | INTERNAL | 未预期内部错误 | 未捕获的异常（`Ctrl+C` 也按此码退出）；用 `--debug` 重跑可看到完整堆栈 |

各命令"退出码"小节写的是实际行为；诊断格式（`text` / `json` / `github`）与全部规则的定义见
[error-codes.md](error-codes.md)。

## 3. 全局选项

| 选项 | 说明 |
|---|---|
| `-h, --help` | 帮助。写在子命令之后就是该子命令的帮助，例如 `docxmgr init --help`。 |
| `--version` | 打印版本号并退出（0）。 |
| `-C DIR`, `--project DIR` | 项目目录。默认当前目录，或从当前目录向上查找。 |
| `--format {text,json,github}` | 诊断输出格式，默认 `text`。 |
| `--quiet` | 只输出诊断与结果，不输出提示性行。 |
| `--debug` | 内部错误时输出完整堆栈。 |

**`--format`。** 只有会产生诊断的命令受它影响：`init`（仅出错时）、`profile show` / `diff`、
`rules explain`、`template build` / `check`、`lint`、`build`。

- `text`（默认）：每条诊断一行 `位置 [级别] 规则ID: 实际（期望：…；建议：…）`，
  末尾一行 `摘要：N error, N warn, N info`。
- `json`：`{"schema_version": 1, "command": …, "summary": {…}, "diagnostics": [ … ]}`，
  外加命令自己的附加字段（`template check` 的 `unused_styles`；`lint --fix` 的 `fixes_applied` /
  `dry_run`；`build` 的 `output` / `pdf` / `pages` / `unverified`）。
- `github`：GitHub Actions 注解 `::error file=…,line=…::title=规则ID::消息`，供 CI 在源码行上打标。
- 个别命令自己解释这个选项：`profile show` 在 `json` 下输出 JSON，其余两种按 TOML 文本；
  `rules explain` 在 `json` 下输出 JSON，`github` 下按文本；`template build` 在 `json` 下输出
  `{"output": …, "sha256": …}`，其余两种在不用 `--quiet` 时输出一行"已生成"；`build` 在 `json` 下
  输出诊断加四个附加字段，`github` 下只输出注解（没有诊断时是一个空行）。
- `rules export` 的 `--format` 是它**自己的**子命令选项（`json` / `markdown`），与全局选项无关。

**`--quiet`。** 压掉的是提示性行：`init` 的两行、占位命令的提示行、`schema export -o` 的
"schema 已导出 → …"、`template measure -o` 的"已写出 …"、`template build` 与 `build` 的"已生成 …"、
`build` 的"未验证 …"、`lint --fix` 的"已修订 …"。结果本身（列表、JSON、测量报告、诊断与摘要行）
照常输出。`--format json` / `github` 下这些提示行本来就不打印。失败信息（如 `build` 的
"构建完成，但…"）走标准错误，不受 `--quiet` 影响。

**`--debug`。** 不加时遇到未预期异常会打印"内部错误（请用 --debug 重跑并附以下信息提交 issue）"、
堆栈和异常名，退出码 5。加上后异常直接抛出，由 Python 打印默认堆栈，**进程退出码变为 1**。

## 4. `docxmgr init`：初始化项目

**用途。** 在目标目录生成一套可直接工作的项目：复制骨架（示例章节、`assets.toml`、`references.toml`、
`.gitattributes`、`.gitignore`、`README.md`），用随包的 `template.toml` 规格生成排版基准模板
`templates/base.docx`，并把它的 sha256 写进 `document.toml`。

```text
docxmgr init [-h] --title TITLE [--id ID] [--language {zh,en}] [--force] [directory]
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `directory` | 否 | 目标目录，默认当前目录；不存在会创建。 |
| `--title TITLE` | 是 | 报告标题，写入 `document.toml` 的 `[project].title` 与 `[meta].title`。 |
| `--id ID` | 否 | 项目 ID。默认由标题生成：只保留拉丁字母和数字，转小写、用连字符连接。纯中文等没有拉丁字符的标题得到 `report-YYYYMMDD`，这种情况请显式给 `--id`。 |
| `--language {zh,en}` | 否 | 骨架与基线 profile 的语言，默认 `zh`。`zh` 用 `zh-technical-report` 与 `zh-base` 模板规格；`en` 用 `en-technical-report` 与 `en-base`。 |
| `--force` | 否 | 目标目录已有 `document.toml` 时允许覆盖。 |

**`--force` 覆盖哪些文件。** 只覆盖 init 拥有的文件：`document.toml`、`assets.toml`、
`references.toml`、`.gitattributes`、`.gitignore`，以及 `templates/` 下的规格与模板
（这两个每次 init 都会重新生成）。**不会**覆盖你写过的正文（`front/`、`body/`、`appendix/`）、
图片和 `README.md`。不加 `--force` 时，已存在的同名文件一律不动，只补缺失的。

**示例。**

```console
> uv run docxmgr init my-report --title "设备验收报告" --id equip-acceptance
已初始化项目 equip-acceptance → <目标目录的绝对路径>（10 个文件；模板 sha256 b69d9cb0e646…）
下一步：docxmgr lint && docxmgr build
```

括号里的 10 是本次写入的骨架文件数，另有 `templates/base.toml` 与 `templates/base.docx` 两个文件。
sha256 每次生成都不同（docx 包内条目带时间戳），清单里登记的就是这一次生成的那一份。

```console
> uv run docxmgr init reports\demo --title "Demo Report" --language en
已初始化项目 demo-report → <绝对路径>（10 个文件；模板 sha256 …）
下一步：docxmgr lint && docxmgr build
```

在当前目录重新初始化、保留已写的正文：`uv run docxmgr init . --title "新标题" --force`。

**退出码。** 0 成功；2 缺 `--title`，或目标已有 `document.toml` 且未加 `--force`；
1 随包的模板规格无效（不应出现）；5 内部错误。

## 5. `docxmgr profile`：查看规范包

**用途。** profile（规范包）决定角色、编号模式、样式映射、版式、引用文字、规则级别与术语。
本命令查看随包内置的两份基线、项目实际生效的配置，以及两份 profile 之间的差异。只读，不改任何文件。

```text
docxmgr profile list
docxmgr profile show [--name NAME] [--section SECTION]
docxmgr profile diff A B
```

### 5.1 `profile list`

列出内置 profile：名字、版本、标题、语言。

```console
> uv run docxmgr profile list
en-technical-report      v0.1.0    English technical report baseline  [en-US]
zh-technical-report      v0.1.0    通用中文技术报告基线  [zh-CN]
```

退出码 0。

### 5.2 `profile show`

**用途。** 显示一份 profile 的内容；不给 `--name` 时显示**项目实际生效的** profile。

| 参数 | 必填 | 说明 |
|---|---|---|
| `--name NAME` | 否 | 内置 profile 名（`profile list` 可见），或一个 `.toml` 文件路径。路径相对**当前目录**，与 `-C` 无关。给了 `--name` 就不再看项目。 |
| `--section SECTION` | 否 | 只显示一个顶层节，如 `numbering`、`styles`、`rules`。节不存在时只输出一个空的 `[节名]`。 |

项目模式下显示的是合并了 `extends` 继承、补齐 schema 默认值之后的结果。项目由 `-C` 指定或从当前目录
向上查找；找不到项目且没给 `--name` 时退出码 3。

```console
> uv run docxmgr profile show --name zh-technical-report --section numbering
[numbering.section]
chapter = "{n}"
section = "{ch}.{n}"
subsection = "{ch}.{n}.{m}"
subsubsection = "{ch}.{n}.{m}.{k}"
appendix = "附录{label}"
appendix_section = "{label}.{n}"
appendix_subsection = "{label}.{n}.{m}"

[numbering.figures]
label = "图{ch}.{n}"
…
```

看项目生效的样式映射（`--format json` 时顶层就是节名）：

```console
> uv run docxmgr -C examples/acceptance-report --format json profile show --section styles
{
  "styles": {
    "body": "Body Text",
    "heading.1": "Heading 1",
    "heading.2": "Heading 2",
    "heading.3": "Heading 3",
    "heading.4": "Heading 4",
    …
```

> **写自定义 profile 的一个坑。** `[styles]` 里带点号的键必须加引号：`"figure.caption" = "Figure Caption"`。
> 不加引号会被 TOML 解析成子表 `[styles.figure]`，`profile show` 看不出问题，
> 但之后 `template check` 会以内部错误（5）退出。

**退出码。** 0；1 profile 不存在或无效（输出 `CFG/PROFILE-NOT-FOUND` 等诊断）；
3 不在项目内又没给 `--name`；2 用法错误。

### 5.3 `profile diff A B`

**用途。** 比较两份 profile 合并后的内容，输出 TOML 文本的 unified diff；没有差异时不输出。

| 参数 | 必填 | 说明 |
|---|---|---|
| `A`、`B` | 是 | 各为内置 profile 名，或 `.toml` 文件路径（路径相对当前目录）。 |

```console
> uv run docxmgr profile diff zh-technical-report en-technical-report
--- zh-technical-report
+++ en-technical-report
@@ -3,7 +3,7 @@
 [profile]
-id = "zh-technical-report"
+id = "en-technical-report"
 version = "0.1.0"
-title = "通用中文技术报告基线"
-description = "中文技术报告：…"
-language = "zh-CN"
+title = "English technical report baseline"
+description = "English technical report: …"
+language = "en-US"
…
```

**退出码。** 0（包括没有差异）；1 任一 profile 加载失败。

## 6. `docxmgr rules`：规则目录

**用途。** 规则 ID 形如 `AREA/NAME`，全部定义在代码里（唯一定义处），文档由它生成。
`rules` 用来列出规则、查看一条规则、解释某条规则在当前项目里为什么是某个级别，以及导出目录。

```text
docxmgr rules list [--area AREA] [--all]
docxmgr rules describe RULE-ID
docxmgr rules explain RULE-ID
docxmgr rules export [--format {json,markdown}] [-o OUTPUT]
```

每条规则有两种状态：**active** 是已有检查实现、会触发；**planned** 是已登记、将在对应阶段实现，
现在不会触发。`docx-manager 0.1.0` 共 154 条，其中 75 条 active（`rules list` 默认只列这些，加
`--all` 才列全）：配置层 16 条 `CFG/`，加上 `lint`、`build` 在解析、编号、文字检查与渲染、资产
链路上实际触发的 59 条；其余 79 条 planned。每条规则当前的状态以 `rules list` 与
[error-codes.md](error-codes.md) 为准。

### 6.1 `rules list`

| 参数 | 必填 | 说明 |
|---|---|---|
| `--area AREA` | 否 | 只列某个 AREA，如 `TEXT`、`DOCX`。 |
| `--all` | 否 | 包含 planned 的规则。默认只列 active。 |

文本输出每行：`规则ID  默认级别  类别  层  fix?  标题`（可修复的规则有 `fix` 标记）。
`--format json` 时输出对象数组，每条含 `rule_id`、`title`、`description`、`default`、`min_level`、
`fixable`、`category`、`layer`、`params`、`can_disable`、`status` 等字段。

```console
> uv run docxmgr rules list --all --area TEXT
TEXT/ABBREV-FIRST-USE              warn  TEAM      project      缩写首现未给全称
TEXT/CAPTION-SPACING               error TEMPLATE  profile      题注编号间距
TEXT/DASH                          error TEAM      profile  fix 破折号
TEXT/DOUBLE-SPACE                  warn  TOOL      core     fix 连续空格
…（共 23 行）
```

退出码 0（即使筛选结果为空）。

### 6.2 `rules describe RULE-ID`

**用途。** 看一条规则的核心定义，与项目无关：默认级别、不可低于的最低级别、类别、层、是否可修复、
状态和说明；有默认参数时一并列出。

```console
> uv run docxmgr rules describe TEXT/NUMBER-GROUPING
TEXT/NUMBER-GROUPING — 长数字分组
  默认级别：error（最低 info）  类别：TEAM  层：profile  可修复：否  状态：planned
  ≥5 位整数用英文逗号每三位分组；排除年份/标准号/版本号/文件名/引用键/小数/编号
  默认参数：{'min_digits': 5}
```

**退出码。** 0；3 规则 ID 未登记。

### 6.3 `rules explain RULE-ID`

**用途。** 回答"这条规则在我的项目里为什么是这个级别"。需要项目上下文（`-C` 或在项目内运行）。
级别按 **核心默认 ← profile `[rules]` ← 项目 `[overrides.rules]`** 逐层覆盖，且不得低于该规则的最低级别。

**示例 1：没有人改过，用核心默认。**

```console
> uv run docxmgr -C examples/acceptance-report rules explain TEXT/QUOTE-STRAIGHT
TEXT/QUOTE-STRAIGHT — 直引号
  生效级别：error
  来源层　：core
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

| 行 | 含义 |
|---|---|
| `生效级别` | 三层决议后的**最终**级别：`error` / `warn` / `info` / `off`。`off` 表示这条规则在当前项目不检查。 |
| `来源层` | 最终级别由**哪一层**定下来：`core`、`profile:<…>` 或 `project:<…>`，取值见下表。 |
| `参数` | profile 与项目两层 `params` 叠加后的规则参数；两层都没写时显示规则的核心默认参数，没有则 `{}`。 |
| `核心默认` | 对照用：核心默认级别、类别、以及允许调到的最低级别。 |

`来源层` 的取值：

| 值 | 何时出现 |
|---|---|
| `core` | profile 和项目都没有写这条规则，用的是核心默认。 |
| `profile:<builtin:文件名>:<行号>` | 这条规则写在某份**内置** profile 的 `[rules]` 里——清单用 `name` 选的那份，或自定义 profile `extends` 的父。文件是随包的那一份，行号是它 `level = …` 所在的行。 |
| `profile:<文件的绝对路径>:<行号>` | 这条规则写在清单 `[profile] path = …` 指向的**自定义** profile 文件里。 |
| `project:<document.toml 的绝对路径>` | 项目的 `[overrides.rules."AREA/NAME"]` 改了这条规则。项目层优先级最高；这一层目前只到文件，不带行号。 |

只要某一层显式写了级别，`来源层` 就算它，哪怕写入的值与上一层相同。profile 层精确到行
（[ADR 006](decisions/006-配置与诊断模型.md)）：行号对的是 `level = …` 那一行，profile 文件一改，
行号就跟着变。

**示例 2：内置 profile 把规则关掉。** `examples/sensor-calibration` 用英文基线，CJK 标点规则被关：

```console
> uv run docxmgr -C examples/sensor-calibration rules explain TEXT/QUOTE-STRAIGHT
TEXT/QUOTE-STRAIGHT — 直引号
  生效级别：off
  来源层　：profile:<builtin:en-technical-report.toml>:201
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

**示例 3：自定义 profile 文件。** 在项目里新增 `profile-team.toml`（带点号的规则 ID 记得加引号）：

```toml
schema_version = 1

[profile]
id = "my-team"
version = "0.1.0"
title = "示例团队技术报告规范"
extends = "zh-technical-report"     # 继承内置基线，只写要改的条目

[rules."TEXT/QUOTE-STRAIGHT"]
level = "warn"
```

并把 `document.toml` 的 `[profile]` 改为 `path = "profile-team.toml"`（`name` 与 `path` 二选一）：

```console
> uv run docxmgr -C my-report rules explain TEXT/QUOTE-STRAIGHT
TEXT/QUOTE-STRAIGHT — 直引号
  生效级别：warn
  来源层　：profile:<项目目录>\profile-team.toml:10
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

本文件没写、从父 profile 继承来的条目，报在**父** profile 的位置：同一个项目里
`rules explain TEXT/PARA-LENGTH` 得到 `生效级别：off`（中文基线关掉了它），`来源层` 是
`profile:<builtin:zh-technical-report.toml>:227`——想改，就在 `profile-team.toml` 里自己写一条。

**示例 4：项目覆盖，带参数。** 在 `my-report\document.toml` 的 `[overrides]` 下加入：

```toml
[overrides.rules."TEXT/PARA-LENGTH"]
level = "warn"
[overrides.rules."TEXT/PARA-LENGTH".params]
max_chars = 800
```

```console
> uv run docxmgr -C my-report rules explain TEXT/PARA-LENGTH
TEXT/PARA-LENGTH — 段落过长
  生效级别：warn
  来源层　：project:<项目目录>\document.toml
  参数　　：{'max_chars': 800}
  核心默认：info（类别 TEAM；最低 info）
```

`<项目目录>` 处打印的是绝对路径，随机器而定。示例 3、4 按上述步骤在 `examples/acceptance-report`
的副本上核对；行号对应本页给出的 `profile-team.toml`（第 10 行 `level = "warn"`）和随包的
`zh-technical-report.toml`（第 227 行 `level = "off"`）。

**示例 5：请求低于最低级别。** 保护类规则（最低级别高于 `info`）不可关闭或降级。
在 `document.toml` 里写 `[overrides.rules."CFG/TOML-SYNTAX"]` 的 `level = "off"` 之后：

```console
> uv run docxmgr -C my-report rules explain CFG/TOML-SYNTAX
CFG/TOML-SYNTAX — TOML 语法
  生效级别：error
  来源层　：core
  参数　　：{}
  核心默认：error（类别 TOOL；最低 error）
<项目目录>\document.toml [error] CFG/RULE-LEVEL-LOCKED: CFG/TOML-SYNTAX 请求 off，但该规则最低允许 error（保护类规则不可关闭或降级）

摘要：1 error, 0 warn, 0 info
```

规则照常解释（请求被忽略，回落到核心默认），项目配置的 error 附在后面，**退出码 3**。
`--format github` 时附加的是注解；`--format json` 时诊断在 `config_diagnostics` 数组里：

```json
{
  "rule_id": "CFG/TOML-SYNTAX",
  "title": "TOML 语法",
  "level": "error",
  "origin": "core",
  "params": {},
  "core_default": "error",
  "category": "TOOL",
  "min_level": "error",
  "config_diagnostics": [ { "rule_id": "CFG/RULE-LEVEL-LOCKED", "severity": "error", "…": "…" } ]
}
```

**示例 6：profile 关掉的规则，项目可以再打开。** 这一例不用改任何文件，直接在
`examples/acceptance-report` 上跑。中文基线把"占位 / 待补文字"关掉了，所以 `lint` 不报"待补"
这类标记，`rules explain` 能告诉你是在哪一层关的：

```console
> uv run docxmgr -C examples/acceptance-report rules explain TEXT/PLACEHOLDER-TEXT
TEXT/PLACEHOLDER-TEXT — 占位/待补文字
  生效级别：off
  来源层　：profile:<builtin:zh-technical-report.toml>:223
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

来源层说明是 profile 那一层关的（随包的 `zh-technical-report.toml` 第 223 行 `level = "off"`）。
不改随包的 profile，在项目的 `document.toml` 里覆盖：

```toml
[overrides.rules."TEXT/PLACEHOLDER-TEXT"]
level = "warn"
```

再跑一次，级别由项目层决定，优先级最高：

```console
> uv run docxmgr -C examples/acceptance-report rules explain TEXT/PLACEHOLDER-TEXT
TEXT/PLACEHOLDER-TEXT — 占位/待补文字
  生效级别：warn
  来源层　：project:<项目目录的绝对路径>\document.toml
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

**退出码。** 0；3 找不到项目、规则 ID 不存在，或项目配置有 error（示例 5）；
1 项目根本加载不了（如 `document.toml` 有 TOML 语法错误，此时只输出诊断）。

### 6.4 `rules export`

**用途。** 导出**全部**规则（active 与 planned），与项目无关。`markdown` 格式就是
[error-codes.md](error-codes.md) 第 3 节的规则目录表。

| 参数 | 必填 | 说明 |
|---|---|---|
| `--format {json,markdown}` | 否 | `markdown`（默认）是 Markdown 表；`json` 是对象数组，每条含 `rule_id`、`title`、`description`、`default`、`min_level`、`fixable`、`category`、`layer`、`status`。这是子命令自己的选项，写在 `rules export` 之后。 |
| `-o OUTPUT` | 否 | 输出文件（UTF-8）。默认写到标准输出。 |

```console
> uv run docxmgr rules export --format json -o rules.json
> uv run docxmgr rules export -o rules-table.md
```

这两个命令成功时不输出任何内容。**退出码** 0；2 用法错误（如 `--format yaml`）。

## 7. `docxmgr template`：排版基准模板

排版基准模板是一份"样式完备"的 `.docx`：构建时只从它取样式、编号、页面设置和页眉页脚。
它由声明式的 `template.toml` 生成，纯文本、可版本化、可 diff；参考文档只用来测量，不当母版
（[ADR 004](decisions/004-DOCX渲染策略.md)）。

```text
docxmgr template build SPEC -o OUTPUT
docxmgr template check [--docx DOCX] [--profile PROFILE]
docxmgr template measure DOCX [-o OUTPUT] [--max-paras N]
docxmgr template show DOCX
```

### 7.1 `template build SPEC -o OUTPUT`

**用途。** 把 `template.toml` 规格生成为 `.docx`，并打印输出文件的 sha256。

| 参数 | 必填 | 说明 |
|---|---|---|
| `spec` | 是 | 模板规格 `.toml`。 |
| `-o, --output OUTPUT` | 是 | 输出 `.docx` 路径。 |

```console
> uv run docxmgr template build examples\acceptance-report\templates\base.toml -o base.docx
已生成 base.docx  sha256=beb983d8f4826584525e4c487b790a7f834c400e0eb4113d984f614b0248acbf
> uv run docxmgr --format json template build examples\acceptance-report\templates\base.toml -o base.docx
{"output": "base.docx", "sha256": "…"}
```

sha256 每次生成都不同（docx 包内条目带时间戳），做不到字节级可复现；承诺的是规格可审计、
产物可核对。因此**重建项目的模板之后，要同步更新 `document.toml` 里 `[template] sha256`**，
否则加载项目时会报 `CFG/TEMPLATE-HASH-MISMATCH`（见 7.2）。

加 `--quiet` 时"已生成 …"一行不打印（退出码与产物不变，没有诊断时整个命令没有输出）；
脚本里要拿 sha256，用 `--format json`。

**退出码。** 0；1 规格文件不存在或不符合 schema（`CFG/FILE-NOT-FOUND`、`CFG/SCHEMA`）；
2 缺 `-o`；5 内部错误（例如样式的 `based_on` 指向不存在的样式）。

### 7.2 `template check`

**用途。** 核对 profile `[styles]` 映射的每个样式名在模板里都存在，缺了报 `DOCX/STYLE-MISSING`。
在项目模式下它还会加载整个项目，所以配置问题（模板哈希不符、未知角色、规则级别被锁……）
会一并报出来。

| 参数 | 必填 | 说明 |
|---|---|---|
| `--docx DOCX` | 否 | 模板 `.docx`。 |
| `--profile PROFILE` | 否 | 内置 profile 名或 `.toml` 路径（路径相对**当前目录**，与 `-C` 无关）。 |

两个参数互相补位，缺的那个从项目取：

| 写法 | 用哪个模板 | 用哪个 profile |
|---|---|---|
| 都不给（在项目内，或用 `-C`） | 项目清单登记的基准模板 | 项目生效的 profile |
| 只给 `--docx` | 给的 | 项目生效的 profile |
| 只给 `--profile` | 项目清单登记的基准模板 | 给的 |
| 两个都给 | 给的 | 给的（不需要项目） |

```console
> uv run docxmgr -C examples/acceptance-report template check
0 error, 0 warn, 0 info
```

项目外又没有同时给两个参数时退出码 2，提示"需要 --docx 与 profile"。
`--profile` 写了不存在的名字则是另一回事：报 `CFG/PROFILE-NOT-FOUND`、**退出 1**，不会被上面的
用法错误盖住。内置 profile 的全部名字见 `docxmgr profile list`：

```console
> uv run docxmgr template check --profile no-such-profile
- [error] CFG/PROFILE-NOT-FOUND: 内置 profile 'no-such-profile' 不存在（期望：en-technical-report、zh-technical-report；建议：docxmgr profile list 查看全部；或用 path 指向自定义 profile 文件）

摘要：1 error, 0 warn, 0 info
```

`--profile` 指向不存在的 `.toml` 文件同理，报的是 `CFG/FILE-NOT-FOUND: profile 文件不存在：…`。

模板或 profile 不匹配时，每个缺的样式一行诊断，退出码 1。下面 `bad-style.toml` 是一份
`[styles]` 里写了 `body = "NoSuch Body Style"` 和 `"figure.caption" = "NoSuch Caption"` 的 profile：

```console
> uv run docxmgr template check --docx base.docx --profile bad-style.toml
docx:word/styles.xml [error] DOCX/STYLE-MISSING: 样式键 'body' 映射到 'NoSuch Body Style'，模板中不存在（期望：模板含样式 'NoSuch Body Style'；建议：在 templates/base.toml 的 [[styles]] 补一个同名样式后重新 template build）
docx:word/styles.xml [error] DOCX/STYLE-MISSING: 样式键 'figure.caption' 映射到 'NoSuch Caption'，模板中不存在（期望：模板含样式 'NoSuch Caption'；建议：在 templates/base.toml 的 [[styles]] 补一个同名样式后重新 template build）

摘要：2 error, 0 warn, 0 info
```

`--format json` 时额外带 `unused_styles`：模板里有、但 profile 没有映射到的样式名
（python-docx 默认文档自带的大量内置样式都在其中，仅供参考）。

**退出码。** 0；1 有 error 级诊断（含 `--profile` 的名字或文件不存在）；2 不在项目内又没同时给
`--docx` 与 `--profile`，或 `--docx` 指向的文件不存在。

### 7.3 `template measure`

**用途。** **只读**地测量一份参考 `.docx`（官方模板、旧报告、任何 Word 文档）：输出每个段落的有效格式
（解析顺序：直接格式 → 样式链 → docDefaults）、样式表、各节页面设置，统计格式签名的出现频次，
并在报告末尾给出一份 `template.toml` **草稿**。原件不会被修改，也不会被当成母版（[ADR 004](decisions/004-DOCX渲染策略.md) 第 3 节）。

| 参数 | 必填 | 说明 |
|---|---|---|
| `docx` | 是 | 参考文档（只读）。 |
| `-o, --output OUTPUT` | 否 | 把**整份 Markdown 报告**写入该文件。默认输出到标准输出。 |
| `--max-paras N` | 否 | 段落格式表最多列出多少个有文字的段落，默认 60。 |

```console
> uv run docxmgr template measure examples\acceptance-report\templates\base.docx
# 测量报告：examples\acceptance-report\templates\base.docx
- 标题：'通用中文技术报告基准模板'  作者：'docx-manager'  创建：…  修改：…  最后保存者：''

## 页面设置（1 节）
- 节 1：210.0×297.0 mm；边距 上20.0 下20.0 左20.0 右20.0； 装订线 0.0 mm；页眉 15.0 页脚 15.0；起始 NEW_PAGE (2)

## 样式表
- P `Bibliography` (id `Bibliography`, basedOn Normal) fonts=宋体/Times New Roman sz=10.5 jc=both
…
## 段落有效格式（按出现顺序，取有文字的段落；直接格式 → 样式链 → docDefaults）
…
## 格式签名频次（高者可作模板样式的依据）
…
## template.toml 草稿（需人工核对后定稿；数值取自最常见签名）
schema_version = 1

[template]
id = "measured"
…
```

**草稿只是起点，不能直接用。** `[defaults]` 取自最常见的段落签名：字体可能还是主题名
（如 `minorEastAsia`），`size_pt` 固定写 12；参考文档没有正文段落时连 `[defaults]` 都没有。
草稿里也没有 `[[styles]]`，直接拿去 `template build` 会报 `CFG/SCHEMA: styles：缺少必填项`。
定稿流程：

1. `template measure 参考文档.docx -o 测量报告.md`；
2. 对照"格式签名频次"和文档里的规范性文字（批注、说明），核对页面与默认字体，
   为每个语义样式键补一条 `[[styles]]`（样式名要对应 profile 的 `[styles]`）；
3. `template build 规格.toml -o templates/base.docx`，再 `template check`；
4. 在 `document.toml` 的 `[template]` 登记 `sha256`、`spec`，需要时用 `derived_from` 记下被测量的原件。

**退出码。** 0；4 文件不存在或不是有效的 `.docx`（python-docx 打不开）——标准错误一行
`错误：文件不存在或不是有效的 .docx：…`，7.4 的 `template show` 相同：

```console
> uv run docxmgr template measure no-such.docx
错误：文件不存在或不是有效的 .docx：Package not found at 'no-such.docx'
```

### 7.4 `template show`

**用途。** 快速列出一份 `.docx` 的页面设置和全部段落 / 字符样式的字体、字号、粗体、对齐、段距、行距。
只读。

| 参数 | 必填 | 说明 |
|---|---|---|
| `docx` | 是 | 要查看的 `.docx`。 |

```console
> uv run docxmgr template show examples\acceptance-report\templates\base.docx
页面：210.0 × 297.0 mm；边距 上20.0 下20.0 左20.0 右20.0
P Bibliography                 Times New Roman 10.5 bold=False | JUSTIFY (3) before=0 after=0 line=254000
P Body Text                    Times New Roman 12.0 bold=False | JUSTIFY (3) before=0 after=0 line=254000
P Body Text 2                  None - bold=None | None before=0 after=6.0 line=2.0
C Body Text 2 Char             None - bold=None
…
```

怎么读：`P` / `C` 是段落 / 字符样式；字体名只显示西文字体（中文字体请用 `template measure`）；
`-` 表示未设置；`line=` 对固定行距是 EMU 整数，除以 12700 得到磅（254000 即固定 20 磅），
对倍数行距是倍数（如 `1.15`）。

**退出码。** 0；4 文件不存在或不是有效的 `.docx`（同 7.3）。

## 8. `docxmgr schema`：配置的 JSON Schema

**用途。** `document.toml`、profile、`assets.toml`、`references.toml`、`template.toml` 五种配置文件
各有一份 JSON Schema，供编辑器做补全和提示。运行时校验用的是包内手写的结构校验器，不依赖它。

```text
docxmgr schema export [-o OUTPUT] [--only {document,profile,assets,references,template}]
docxmgr schema list
```

### 8.1 `schema list`

```console
> uv run docxmgr schema list
document
profile
assets
references
template
```

退出码 0。

### 8.2 `schema export`

| 参数 | 必填 | 说明 |
|---|---|---|
| `-o, --output OUTPUT` | 否 | 输出目录。给了就逐个写文件 `<名字>.toml.schema.json`（目录不存在会创建）；不给则把五份 schema 依次打印到标准输出。 |
| `--only NAME` | 否 | 只导出一个，名字取自 `schema list`。 |

```console
> uv run docxmgr schema export -o schemas
schema 已导出 → schemas
> dir schemas
assets.toml.schema.json
document.toml.schema.json
profile.toml.schema.json
references.toml.schema.json
template.toml.schema.json
```

Schema 为 draft 2020-12，`$id` 形如 `https://docx-manager.invalid/schema/document.toml`。
**退出码** 0；2 用法错误。

## 9. `docxmgr lint`：源稿级检查

**用途。** 只读地检查 Markdown 源稿与项目清单，回答"这份稿子合不合规范"：受限 Markdown 方言
（`MD/`：原始 HTML、脚注、删除线、制表符、CRLF……）、标题（手写编号、层级过深或跳跃）、图表与
公式的结构（`STRUCT/`）、交叉引用（`XREF/`：悬空引用、手写显示号）、公式（`MATH/`：`\tag`、
空公式），以及措辞层面的文字规范（`TEXT/`：直引号、中英文间空格、半角标点、连续空格、行尾
空格、占位文字）。**默认只报告，不改任何文件。**

哪些规则生效、是什么级别由项目决议决定（6.3）：`off` 的不跑，尚未实现的（planned）也不跑——
所以 `lint` 通过的含义是"已实现的规则都过了"。`build` 不做这些文字规范检查（第 10 节）。
例如中文基线把 `TEXT/PLACEHOLDER-TEXT` 关成了 `off`，`lint` 就不报"待补 / TODO"这类标记；
想让它报，在项目的 `[overrides.rules]` 里打开即可（6.3 示例 6）。
项目里没有登记进 `[[parts]]` 的 `.md` 文件也会报（`MD/FILE-NOT-IN-MANIFEST`，warn）；
`README.md` 与 `build/`、`templates/`、`.scratch/` 等目录里的不算。

```text
docxmgr lint [--fix] [--dry-run] [--strict] [--part ID]…
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--fix` | 否 | 把**确定性修订**（见下表）写回源文件。加 `--quiet` 只是不打印"已修订"行，文件照样写。 |
| `--dry-run` | 否 | 只与 `--fix` 搭配：打印将要应用的 unified diff，**不写文件**。单独给没有作用。 |
| `--strict` | 否 | warn 也算失败：有 warn 时退出 1。 |
| `--part ID` | 否 | 只对 `[[parts]]` 中 `id` 为 ID 的部件跑逐文件检查，可重复给出；ID 不存在时退出 3。编号与交叉引用仍然对全部部件做，跨部件的引用不会因此假报。 |

**示例 1：干净的项目。** 没有诊断时只有一行摘要；仓库的两套样例都是 0：

```console
> uv run docxmgr -C examples/acceptance-report lint
0 error, 0 warn, 0 info
```

**示例 2：有问题的源稿。** 在 `examples/acceptance-report/body/01_overview.md` 末尾追加这几行
（标题带手写编号、直引号、半角逗号、连续空格、手写显示号、公式里写了 `\tag`）：

```markdown
### 3.1.1 总体设计 {#sec:design}

本报告采用"双层架构"方案, 包括感知与决策两层。  这里有两个空格。系统构成如图2.1所示。

$$ y = ax^2 \tag{1} $$
```

```console
> uv run docxmgr -C examples/acceptance-report lint
body/01_overview.md [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  这⟫
body/01_overview.md [error] TEXT/PUNCT-FULLWIDTH: 中文句子里用了半角标点：'案,'（建议：改为全角 ，；：！？）  ⟪案,⟫
body/01_overview.md [error] TEXT/QUOTE-STRAIGHT: 直引号：'"双层架构"'（期望：弯引号 “…”；建议：改为中文弯引号（可 --fix））  ⟪"双层架构"⟫
body/01_overview.md [warn] XREF/LITERAL-REF: 手写显示号：'图2.1'（期望：交叉引用写 [@fig:id] / [@tab:id] / [@eq:id] / [@sec:id]；建议：改为 [@…] 引用（重排后显示号会自动同步））  ⟪图2.1⟫
body/01_overview.md:44 [error] MD/HEADING-NUMBER-HANDWRITTEN: 手写标题编号：'3.1.1 总体设计'（期望：只写标题文字，编号自动生成；建议：改为 # 总体设计 {#sec:id}）  ⟪3.1.1 总体设计⟫
body/01_overview.md:48:13 [error] MATH/TAG-NOT-ALLOWED: 手写公式编号 \tag{}：'$$ y = ax^2 \\tag{1} $$'（建议：删除 \tag，用 $$ {#eq:id}）  ⟪$$ y = ax^2 \tag{1} $$⟫

摘要：4 error, 2 warn, 0 info
```

怎么读：

- 位置是 `文件:行[:列]`。文字类规则（`TEXT/`）和手写显示号目前**只报到文件**，没有行号——
  拿行尾 `⟪…⟫` 里的原文片段去文件里搜。诊断按位置、规则 ID 排序，所以不带行号的排在前面。
- 级别来自项目决议：`TEXT/DOUBLE-SPACE`、`XREF/LITERAL-REF` 默认 warn，其余四条是 error，
  所以摘要 `4 error, 2 warn`，退出 1。

**示例 3：`--strict`。** 只有 warn 时默认退出 0，加 `--strict` 退出 1，输出不变。把上面追加的
内容换成一句带连续空格的话（`本段末尾有连续空格。  完。`）：

```console
> uv run docxmgr -C examples/acceptance-report lint
body/01_overview.md [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  完⟫

摘要：0 error, 1 warn, 0 info
> uv run docxmgr -C examples/acceptance-report lint --strict
body/01_overview.md [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  完⟫

摘要：0 error, 1 warn, 0 info
```

**示例 4：`--fix --dry-run`。** 先看 diff，不写文件。接示例 2：

```console
> uv run docxmgr -C examples/acceptance-report lint --fix --dry-run
--- <项目目录的绝对路径>\body\01_overview.md
+++ <项目目录的绝对路径>\body\01_overview.md (fixed)
@@ -43,6 +43,6 @@
 
-### 3.1.1 总体设计 {#sec:design}
+### 总体设计 {#sec:design}
 
-本报告采用"双层架构"方案, 包括感知与决策两层。  这里有两个空格。系统构成如图2.1所示。
+本报告采用“双层架构”方案， 包括感知与决策两层。 这里有两个空格。系统构成如图2.1所示。
 
-$$ y = ax^2 \tag{1} $$
+$$ y = ax^2 $$
body/01_overview.md [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  这⟫
…（诊断同示例 2，共 6 条）

摘要：4 error, 2 warn, 0 info
将修订 1 个文件
```

diff 在前，诊断与摘要在后，最后一行 `将修订 N 个文件`（`--quiet` 不打印）。确认无误后去掉
`--dry-run` 才真正写入，最后一行变成 `已修订 N 个文件`。`--format json` 下不打印 diff，
输出是纯 JSON，多出 `fixes_applied`（`--dry-run` 时恒为 0）与 `dry_run` 两个字段。

`--fix` 只做"改写法、不改意思"的确定性修订，并且只对项目里**没有关成 `off`** 的可修复规则做
对应的修订（英文基线关了 `TEXT/QUOTE-STRAIGHT`，就不会去改引号）：

| 规则 | 修订 |
|---|---|
| `MD/HEADING-NUMBER-HANDWRITTEN` | 删掉标题文字开头的编号（`### 3.1.1 总体设计` → `### 总体设计`）。 |
| `MATH/TAG-NOT-ALLOWED` | 删掉**行间公式**（`$$…$$`，单行或多行块）里的 `\tag{…}`，`{#eq:id}` 等属性保留。行内 `$…$` 和代码块里的 `\tag` 既不报也不改。 |
| `TEXT/QUOTE-STRAIGHT` | `"…"` → `“…”`。 |
| `TEXT/PUNCT-FULLWIDTH` | 汉字后的半角 `,` `.` `;` `:` → 全角 `，` `。` `；` `：`。 |
| `TEXT/DOUBLE-SPACE` | 连续空格 → 一个空格。 |
| `MD/UNSUPPORTED-HARD-BREAK` | 删掉行尾两个空格的硬换行。 |
| `TEXT/TRAILING-SPACE` | 删掉行尾的空格与制表符。 |
| `MD/UNSUPPORTED-ENTITY` | `&amp;` → `&`。 |

永远不碰：围栏代码块、行内公式 `$…$`、HTML 注释、链接与图片路径、URL、行内代码；行间公式块
`$$…$$` 里只删 `\tag{…}`，别的一律不动。手写显示号这类需要人判断的问题不自动改——所以
`--fix` 之后要再跑一次 `lint`。

`rules list` 里带 `fix` 标记的规则目前共 12 条，上表是其中 `--fix` 已实现的 8 条；
`MD/BOM`、`MD/LEGACY-EMBED`、`MD/TAB`、`TEXT/SPACE-ZH-EN` 标了可修复，但 `--fix` 还没有做，
需要手改。

**示例 5：`--part`。** 只看某一章：

```console
> uv run docxmgr -C examples/acceptance-report lint --part ch-overview
…（只列 ch-overview 这一个部件的诊断）
> uv run docxmgr -C examples/acceptance-report lint --part nope
错误：未找到部件 ['nope']
```

ID 取自 `document.toml` 的 `[[parts]].id`，可重复给出（`--part abstract --part ch-results`）。
后一条退出 3。

**退出码。**

| 码 | 何时 |
|---|---|
| 0 | 没有 error（`--strict` 时也没有 warn）。`--fix` 模式下只要项目能加载就是 0，哪怕诊断里还有改不了的 error。 |
| 1 | 有 error 级诊断；`--strict` 下有 warn。 |
| 3 | 不在项目内；项目加载不了；`--part` 给了不存在的部件 ID。 |

注意 `lint` 与 `build`、`rules explain` 的一点差别：项目配置本身有 error（例如模板哈希不符
`CFG/TEMPLATE-HASH-MISMATCH`）时，`lint` 照常检查源稿，把配置的 error 一并计入结果，退出 **1**
（另两个命令是 3）。

## 10. `docxmgr build`：构建 DOCX 与 PDF

**用途。** 把项目的受限 Markdown 装配成一份 Word 文档：按 `document.toml` 的 `[[parts]]` 顺序，
从排版基准模板取样式、页面设置和页眉页脚，解析源稿、生成编号与交叉引用，按 profile 的角色
（封面、目录、正文、参考文献……）逐部件渲染；公式写成 Word 原生公式（OMML），SVG 原生嵌入并附
PNG 后备。默认输出 `build/<project-id>.docx`；加 `--pdf` 再导出同名 PDF。

```text
docxmgr build [--pdf] [--backend {word,libreoffice,auto}] [-o OUTPUT] [--strict] [--keep-going]
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--pdf` | 否 | 同时导出 PDF，和 DOCX 同目录、同名 `.pdf`。需要 Word 或 LibreOffice，见下文"PDF 后端"。 |
| `--backend {word,libreoffice,auto}` | 否 | 只影响 `--pdf`。`auto`（默认）先试 Word，不行再试 LibreOffice；`word` / `libreoffice` 只用指定的那一个。 |
| `-o, --output OUTPUT` | 否 | DOCX 输出路径，**相对当前目录**而不是项目目录。默认 `<项目目录>/build/<project-id>.docx`。 |
| `--strict` | 否 | warn 也算失败：有 warn 时退出 1。 |
| `--keep-going` | 否 | 项目配置有 error 时仍然渲染（默认不渲染，退出 3）。 |

**示例。** 仓库自带两套样例，在仓库根目录运行：

```console
> uv run docxmgr -C examples/acceptance-report build --pdf
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\acceptance-report.docx 与 PDF（word，11 页）
> uv run docxmgr -C examples/sensor-calibration build --pdf
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\sensor-calibration.docx 与 PDF（word，4 页）
```

第一行是诊断摘要（有诊断时，各条诊断按 `--format` 排在它前面）；第二行是产物路径，`--pdf` 时
括号里注明实际使用的后端与页数。两行都走标准输出；第二行在 `--quiet` 或 `--format json` /
`github` 下不打印。不给 `--pdf` 就只出 DOCX；`--strict` 在没有 warn 时与不加完全一样：

```console
> uv run docxmgr -C examples/sensor-calibration build --strict
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\sensor-calibration.docx
```

`--format json` 时在诊断之外多出 `output` / `pdf` / `pages` / `unverified` 四个字段：

```console
> uv run docxmgr -C examples/sensor-calibration --format json build --pdf
{
  "schema_version": 1,
  "command": "build",
  "summary": {
    "error": 0,
    "warn": 0,
    "info": 0
  },
  "diagnostics": [],
  "output": "<项目目录的绝对路径>\\build\\sensor-calibration.docx",
  "pdf": "<项目目录的绝对路径>\\build\\sensor-calibration.pdf",
  "pages": 4,
  "unverified": []
}
```

**退出码。**

| 码 | 何时 |
|---|---|
| 0 | 渲染完成，没有 error（`--strict` 时也没有 warn），要求的 PDF 已生成。 |
| 1 | DOCX 已写出，但有未通过之处：渲染时有 error 级诊断；`--strict` 下有 warn；或要求了 `--pdf` 却没有可用的渲染后端（标准错误一行 `构建完成，但要求了 --pdf 但 PDF 未生成。`）。 |
| 2 | 用法错误，例如 `--backend` 给了合法值以外的值。 |
| 3 | 不在项目内；或项目配置有 error（清单、profile、模板哈希、规则级别……）。默认**不渲染、不动 `build/` 里的旧产物**，标准错误提示 `错误：项目配置有 error，未构建（加 --keep-going 强制）`。 |
| 4 | 环境问题：`--keep-going` 时基准模板文件缺失（`错误：基准模板不存在：…`）；文件无法访问（是目录、无权限）。 |
| 5 | 内部错误。 |

"失败但产物已写出"的两种情形要分清：

- **渲染时有 error**（图片缺失 `ASSET/MISSING`、引用了不存在的 ID `XREF/UNRESOLVED` 等）：
  DOCX 照样写出并**替换旧文件**，退出 1。带 error 的产物不能交付，请以退出码为准。
- **`--pdf` 没成功**：DOCX 是新的，但 `build/` 里上一次的 PDF **不会被删掉**，看上去像成功——
  同样以退出码为准。

**PDF 后端。** `--pdf` 需要 Word 或 LibreOffice 之一，输出行括号里写的就是实际使用的后端：

| `--backend` | 前提 | 行为 |
|---|---|---|
| `auto`（默认） | 下面任一可用 | 先试 Word，出错再试 LibreOffice。 |
| `word` | Windows 桌面版 Word，加上可选依赖 `pywin32`（`uv sync --extra word`） | 后台打开 DOCX，更新全部域与目录、重新分页后导出。PDF 里的目录和交叉引用是刷新过的。 |
| `libreoffice` | LibreOffice：`soffice` 在 `PATH` 或默认安装目录，或环境变量 `DOCXMGR_LIBREOFFICE` 指向它 | headless 转换，**不更新目录域**——PDF 的目录处是占位文字"（目录在 Word 中打开后按 F9 更新）"，只适合快速预览版式（[ADR 005](decisions/005-三级验收与后端标注.md)）。 |

```console
> uv run docxmgr -C examples/acceptance-report build --pdf --backend libreoffice
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\acceptance-report.docx 与 PDF（libreoffice，11 页）
```

两个后端是不同的排版引擎：本机两套样例页数相同（11 / 4），换一份文档未必——交付前请用实际
交付所用的后端出 PDF。

一个都不可用时，DOCX 照常写出，**退出 1**；原因写在 `--format json` 的 `unverified` 里：

```console
> uv run docxmgr -C examples/sensor-calibration build --pdf
0 error, 0 warn, 0 info
构建完成，但要求了 --pdf 但 PDF 未生成。
> uv run docxmgr -C examples/sensor-calibration --format json build --pdf
{
  …
  "output": "<项目目录的绝对路径>\\build\\sensor-calibration.docx",
  "pdf": null,
  "pages": null,
  "unverified": [
    "PDF 渲染（无可用渲染后端。word: ImportError: No module named 'win32com.client'；libreoffice: RenderBackendError: 未找到 LibreOffice（soffice））"
  ]
}
```

上例是在装有 Word 和 LibreOffice 的机器上临时禁用两个后端后得到的：`word:` 后面是什么，取决于
这台机器缺的是 `pywin32` 还是 Word 本身；`libreoffice:` 后面是没装 LibreOffice 的情形。
`构建完成，但…` 一行走标准错误，`--quiet` 也压不掉。PDF 生成但读不出页数（缺可选依赖
`pypdfium2`，`uv sync --extra pdf`）不算失败：多一行 `未验证：PDF 页数`，退出 0。

**build 检查什么。** `build` 只回答"能不能正确生成文档"：清单与配置（`CFG/`）、受限 Markdown
方言（`MD/`）、重复 ID 与悬空交叉引用（`STRUCT/DUP-ID`、`XREF/…`）、公式（`MATH/`）、图片与资源
（`ASSET/`）、参考文献键（`BIB/`）。措辞、标点、空格、数字分组、术语等**文字规范不在 build 里**，
由 [`lint`](#9-docxmgr-lint源稿级检查) 负责——`build` 退出 0 不代表文字规范通过。

**还要知道的三件事。**

- **目录是域。** DOCX 里的目录要在 Word 中按 F9（或"更新目录"）才显示条目；`--pdf` 走 Word
  后端时已自动刷新，走 LibreOffice 则没有（见上）。
- **不写半成品。** 先写 `build/<名字>.tmp.docx`，整份文档生成成功后才改名覆盖；渲染中途崩溃
  不会损坏上一次的产物。
- **可选依赖。** SVG 图需要 `resvg-py`（`uv sync --extra svg`）生成 PNG 后备，公式需要 Office
  自带的 `MML2OMML.XSL`（找到的途径：环境变量 `DOCXMGR_MML2OMML_XSL` → 注册表里的 Word 安装
  位置 → `Program Files` 下的 Office 目录）。缺了分别报 `ASSET/CONVERTER-MISSING`、
  `MATH/NO-BACKEND`，都是 error 级诊断，所以退出 1 而不是 4。

## 11. 占位命令

以下命令目前只注册了名字，**尚不做事**：

| 命令 | 已定的参数 | 实现阶段 |
|---|---|---|
| `verify` | 无 | 阶段 3 |
| `assets` | 无（计划 list / check / deps） | 阶段 4 |
| `review` | 无 | 阶段 5 |
| `versions` | 无 | 阶段 5 |

它们都要求在项目内运行：找不到项目时退出码 3；在项目内只打印一行提示并返回 0：

```console
> uv run docxmgr -C examples/acceptance-report verify
docxmgr verify：将在后续阶段实现；当前项目 <项目目录的绝对路径>
```

**返回 0 不代表检查通过。** 占位命令既不加载也不校验项目，`document.toml` 写坏了照样返回 0。
加 `--quiet`（或 `--format json` / `github`）时连提示行也不打印。

## 12. 常用组合

**新建 → lint → build → verify。** `lint`、`build` 已可用；`verify` 在阶段 3 前是占位，只打印提示。

```console
uv run docxmgr init my-report --title "设备验收报告" --id equip-acceptance
uv run docxmgr -C my-report lint                    # 源稿检查：有 error 先改稿
uv run docxmgr -C my-report build --pdf             # my-report\build\equip-acceptance.docx + .pdf
uv run docxmgr -C my-report verify                  # 阶段 3 前只打印提示
```

**改完稿再出一版，或放进 CI。** `--strict` 让 warn 也挡住流程：

```console
uv run docxmgr -C my-report lint --strict
uv run docxmgr -C my-report build --pdf --strict
```

**换语言 / 换模板：同一个包只换配置。** 仓库的两套样例用同一个包，差别只在配置：
`document.toml` 的 `[profile] name`（`zh-technical-report` / `en-technical-report`：纸张、字体、
编号、引用文字、规则级别）和 `[template]` 登记的基准模板（各自的 `templates/base.toml` 规格：
A4 + 宋体 / Letter + Calibri）。要换团队规范就换这两处，不动工具：

```console
uv run docxmgr -C examples/acceptance-report build --pdf
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\acceptance-report.docx 与 PDF（word，11 页）
uv run docxmgr -C examples/sensor-calibration build --pdf
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\sensor-calibration.docx 与 PDF（word，4 页）
uv run docxmgr -C examples/sensor-calibration rules explain TEXT/QUOTE-STRAIGHT
TEXT/QUOTE-STRAIGHT — 直引号
  生效级别：off
  来源层　：profile:<builtin:en-technical-report.toml>:201
  …
```

**查规则来源。** 这条规则为什么是这个级别、该去哪个文件改：

```console
uv run docxmgr -C my-report rules explain TEXT/QUOTE-STRAIGHT
uv run docxmgr -C my-report --format json rules explain TEXT/QUOTE-STRAIGHT
uv run docxmgr rules describe TEXT/QUOTE-STRAIGHT
uv run docxmgr rules list --all --area TEXT
```

`来源层` 是 `core` 就去 profile 的 `[rules]` 里改；是 `profile:<…>` 就去那份 profile 改，
或在项目的 `[overrides.rules]` 里覆盖；是 `project:<…>` 就在 `document.toml` 里改。

**核对模板。** 样式映射是否齐全、模板是否与清单登记一致；改了规格之后如何重建：

```console
uv run docxmgr -C my-report template check
uv run docxmgr -C my-report --format json template check
uv run docxmgr template show my-report\templates\base.docx

uv run docxmgr template build my-report\templates\base.toml -o my-report\templates\base.docx
uv run docxmgr -C my-report template check
```

最后一条在没更新清单时会报 `CFG/TEMPLATE-HASH-MISMATCH`（退出码 1）：把 `template build` 打印的
sha256 填进 `document.toml` 的 `[template] sha256` 再查一次即可。想从一份参考文档提炼规格，
用 `template measure`（见 7.3）。

**导出 schema。**

```console
uv run docxmgr schema list
uv run docxmgr schema export -o schemas
uv run docxmgr schema export --only document
```

## 13. 已知限制（2026-12-20 对账）

与 ADR 对照时尚未落地、或行为容易误解的地方；上文对应位置都有说明，这里集中列出：

- **`build` 失败不等于产物没写。** 渲染有 error 时 DOCX 照样替换旧文件；`--pdf` 失败时旧 PDF
  不删。一律以退出码为准（第 10 节）。
- **环境缺失不都是退出码 4。** 缺公式后端（`MATH/NO-BACKEND`）、缺 SVG 转换器
  （`ASSET/CONVERTER-MISSING`）、`--pdf` 没有渲染后端，目前分别是 error 级诊断与"PDF 未生成"，
  退出 1；只有文件不存在或打不开才是 4。
- **定位精度不一。** `rules explain` 的项目层来源只到文件，不带行号。
- **`lint` 的三个行为要知道。** 文字类规则（`TEXT/`）和手写显示号只报到文件，没有行号，靠行尾
  `⟪…⟫` 的原文片段去搜；项目配置本身有 error（如模板哈希不符）时 `lint` 退出 1 而不是 3，
  `--fix` 模式则恒为 0；`rules list` 里带 `fix` 标记的 12 条规则里，`--fix` 只实现了 8 条
  （第 9 节）。
- **ADR 里规划、尚未实现：** ADR 005 的构建元数据 `build/*.build.json`、`--timings`、
  `--require <级别>:<后端>`；ADR 003 的 pandoc 公式兜底还没接入（公式只走 Office 的
  `MML2OMML.XSL`）。
