# docxmgr 命令行参考

> **状态：阶段 1。** `init` / `profile` / `rules` / `template` / `schema` 已实现；
> `lint` / `build` / `verify` / `assets` / `review` / `versions` 目前是**占位**——只打印一行提示并返回 0，
> 将在后续阶段实现，届时同步更新本文（见[第 9 节](#9-占位命令)）。
>
> 本文的每条命令、参数和示例输出都与代码逐条对账：`docx-manager 0.1.0`，2026-12-20。
> 规则目录与退出码总表见 [error-codes.md](error-codes.md)，设计依据见 [decisions/](decisions/)，
> 持续集成见 [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)。

## 1. 概述

`docxmgr` 是 docx-manager 的命令行入口：以 `document.toml` 为项目清单，把受限 Markdown 构建成 Word 报告，
并在源稿、DOCX、PDF 三个级别做检查。装好包（`uv sync` 或安装 wheel）后直接运行 `docxmgr`；
在仓库里用 `uv run docxmgr`，下文示例一律如此书写，并假定当前目录是仓库根目录。

| 命令 | 作用 | 状态 |
|---|---|---|
| [`init`](#4-docxmgr-init初始化项目) | 初始化新项目：骨架 + 基准模板 + `document.toml` | 已实现 |
| [`lint`](#9-占位命令) | 源稿级检查（只报告，不改字） | 占位，阶段 3 |
| [`build`](#9-占位命令) | Markdown → DOCX（可选 PDF） | 占位，阶段 2 |
| [`verify`](#9-占位命令) | 源稿 / DOCX / PDF 三级验收 | 占位，阶段 3 |
| [`assets`](#9-占位命令) | 资源清单：list / check / deps | 占位，阶段 4 |
| [`review`](#9-占位命令) | 审阅稿导出与来稿回收 | 占位，阶段 5 |
| [`versions`](#9-占位命令) | 版本索引 | 占位，阶段 5 |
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
- 需要项目上下文的命令（`rules explain`、`template check`、`profile show` 的项目模式、全部占位命令）
  用 `-C DIR` 指定项目目录；不指定时从当前目录**向上**查找清单文件，所以在项目的子目录里运行也可以。
  清单文件名是 `document.toml`（也接受 `docxmgr.toml`）。
- `profile` / `rules` / `template` / `schema` 必须带 ACTION，否则以 2 退出。
- 不带 COMMAND 时只打印帮助，退出码 0；`docxmgr --version` 打印 `docx-manager 0.1.0`。

## 2. 退出码

| 码 | 常量 | 含义 | 阶段 1 的典型情形 |
|---|---|---|---|
| 0 | OK | 通过（可能有 warn / info） | 命令成功；`template check` 没有 error |
| 1 | DIAGNOSTICS | 存在 error 级诊断，或要求的验收级别未被验证 | `template check` 发现 `DOCX/STYLE-MISSING` 或 `CFG/TEMPLATE-HASH-MISMATCH`；profile 加载失败 |
| 2 | USAGE | 命令行参数错误 | 未知子命令、缺必填参数、全局选项写在子命令之后、`init` 的目标已有 `document.toml` 而未加 `--force` |
| 3 | CONFIG | 项目 / 配置无效 | 找不到项目；规则 ID 不存在；`rules explain` 时项目配置有 error |
| 4 | ENVIRONMENT | 环境前置条件缺失（渲染后端、公式转换器、字体） | 阶段 1 还没有命令返回 4；`build --pdf`、`verify` 实现后启用 |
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
`rules explain`、`template build` / `check`。

- `text`（默认）：每条诊断一行 `位置 [级别] 规则ID: 实际（期望：…；建议：…）`，
  末尾一行 `摘要：N error, N warn, N info`。
- `json`：`{"schema_version": 1, "command": …, "summary": {…}, "diagnostics": [ … ]}`，
  外加命令自己的附加字段（例如 `template check` 的 `unused_styles`）。
- `github`：GitHub Actions 注解 `::error file=…,line=…::title=规则ID::消息`，供 CI 在源码行上打标。
- 个别命令自己解释这个选项：`profile show` 在 `json` 下输出 JSON，其余两种按 TOML 文本；
  `rules explain` 在 `json` 下输出 JSON，`github` 下按文本；`template build` 在 `json` 下输出
  `{"output": …, "sha256": …}`，其余两种输出一行"已生成"。
- `rules export` 的 `--format` 是它**自己的**子命令选项（`json` / `markdown`），与全局选项无关。

**`--quiet`。** 压掉的是提示性行：`init` 的两行、占位命令的提示行、`schema export -o` 的
"schema 已导出 → …"、`template measure -o` 的"已写出 …"。结果本身（列表、JSON、测量报告）照常输出。
`--format json` / `github` 下这些提示行本来就不打印。`template build` 的"已生成 …"一行不受
`--quiet` 影响。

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
现在不会触发。阶段 1 共 138 条，其中 14 条 active（全部是 `CFG/`）。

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

`来源层` 的四种取值：

| 值 | 何时出现 |
|---|---|
| `core` | profile 和项目都没有写这条规则，用的是核心默认。 |
| `profile:<builtin>` | 清单用 `[profile] name = …` 选了内置 profile，且该 profile 的 `[rules]` 里显式写了这条规则。 |
| `profile:<文件的绝对路径>` | 清单用 `[profile] path = …` 指向自定义 profile 文件，且这条规则在合并后的 profile 里出现（包括从 `extends` 的父 profile 继承来的）。 |
| `project:<document.toml 的绝对路径>` | 项目的 `[overrides.rules."AREA/NAME"]` 改了这条规则。项目层优先级最高。 |

只要某一层显式写了级别，`来源层` 就算它，哪怕写入的值与上一层相同。目前来源层只精确到文件，不带行号。

**示例 2：内置 profile 把规则关掉。** `examples/sensor-calibration` 用英文基线，CJK 标点规则被关：

```console
> uv run docxmgr -C examples/sensor-calibration rules explain TEXT/QUOTE-STRAIGHT
TEXT/QUOTE-STRAIGHT — 直引号
  生效级别：off
  来源层　：profile:<builtin>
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
  来源层　：profile:<项目目录>\profile-team.toml
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

从父 profile 继承来的条目也算这一层：同一个项目里 `rules explain TEXT/PARA-LENGTH` 得到
`生效级别：off`（中文基线关掉了它），`来源层` 同样是 `profile:<项目目录>\profile-team.toml`。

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

`<项目目录>` 处打印的是清单的绝对路径，随机器而定。示例 3、4 的输出是在
`examples/acceptance-report` 的副本上按上述步骤实跑得到的。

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

项目外又没有同时给两个参数时退出码 2，提示"需要 --docx 与 profile"；
`--profile` 写了不存在的名字时也是这条提示，可用 `docxmgr profile show --name <名字>` 确认。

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

**退出码。** 0；1 有 error 级诊断；2 不在项目内又没同时给 `--docx` 与 `--profile`，
或 `--docx` 指向的文件不存在。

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

**退出码。** 0；5 文件不存在或不是 `.docx`（当前表现为内部错误）。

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

**退出码。** 0；5 文件不存在或不是 `.docx`（当前表现为内部错误）。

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

## 9. 占位命令

以下命令在阶段 1 只注册了名字和参数，**尚不做事**：

| 命令 | 已定的参数 | 实现阶段 |
|---|---|---|
| `lint` | 无 | 阶段 3 |
| `build` | `--pdf`、`--backend {word,libreoffice}`、`-o OUTPUT` | 阶段 2 |
| `verify` | 无 | 阶段 3 |
| `assets` | 无（计划 list / check / deps） | 阶段 4 |
| `review` | 无 | 阶段 5 |
| `versions` | 无 | 阶段 5 |

它们都要求在项目内运行：找不到项目时退出码 3；在项目内只打印一行提示并返回 0：

```console
> uv run docxmgr -C examples/acceptance-report build --pdf
docxmgr build：将在后续阶段实现；当前项目 <项目目录的绝对路径>
```

**返回 0 不代表检查通过。** 占位命令既不加载也不校验项目，`document.toml` 写坏了照样返回 0。
加 `--quiet`（或 `--format json` / `github`）时连提示行也不打印。

## 10. 常用组合

**新建 → lint → build → verify。** 后三步在阶段 1 是占位，只打印提示。

```console
uv run docxmgr init my-report --title "设备验收报告" --id equip-acceptance
uv run docxmgr -C my-report lint
uv run docxmgr -C my-report build --pdf
uv run docxmgr -C my-report verify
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
