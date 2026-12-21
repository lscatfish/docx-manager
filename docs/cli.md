# docxmgr 命令行参考

> **状态：阶段 4 进行中。** `init` / `profile` / `rules` / `template` / `schema` / `lint` / `build` / `verify`
> / `assets` 已实现；`review` / `versions` 目前是**占位**——只打印一行提示并返回 0，
> 已在阶段 5 实现（见[第 13 节](#13-docxmgr-review审阅稿导出与来稿回收)）；`versions` 的职责由 `review list` / `review rollback` 承担。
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
| [`verify`](#11-docxmgr-verify三级验收) | 源稿 / DOCX / PDF 三级验收（分开报告，列出未验证项） | 已实现 |
| [`assets`](#12-docxmgr-assets资源清单list--check--deps) | 资源清单：list / check / deps（按需拉取、仅看 Markdown 的预检） | 已实现 |
| [`review`](#13-docxmgr-review审阅稿导出与来稿回收) | 审阅稿导出与来稿回收：export / import / compare / apply / list / rollback | 已实现（阶段 5） |
| ~~`versions`~~ | 版本索引与回滚 | 不单独设命令：`review list` 列索引、`review rollback` 回滚（见 [open-questions Q25](open-questions.md)） |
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
  `verify`、`assets`、`review`）
  用 `-C DIR` 指定项目目录；不指定时从当前目录**向上**查找清单文件，所以在项目的子目录里运行也可以。
  清单文件名是 `document.toml`（也接受 `docxmgr.toml`）。
- `profile` / `rules` / `template` / `schema` 必须带 ACTION，否则以 2 退出。
- 不带 COMMAND 时只打印帮助，退出码 0；`docxmgr --version` 打印 `docx-manager 0.1.0`。

## 2. 退出码

| 码 | 常量 | 含义 | 典型情形 |
|---|---|---|---|
| 0 | OK | 通过（可能有 warn / info） | 命令成功；`template check`、`lint` 没有 error；`build` 没有 error 且要求的 PDF 已生成；`verify` 没有 error 且 `--require` 都满足 |
| 1 | DIAGNOSTICS | 存在 error 级诊断，或要求的验收级别未被验证 | `lint` 发现源稿问题（内容类 error，或配置类与内容类混杂）、`--fix` 真修后仍有 error；`template check` 发现 `DOCX/STYLE-MISSING` 或 `CFG/PROFILE-NOT-FOUND`；profile 加载失败；`build` 渲染时有 error（产物仍写出）、`--strict` 下有 warn，或要求了 `--pdf` 却没有可用的渲染后端；`verify` 有 error、`--strict` 下有 warn，或 `--require` 的级别未执行 / 后端不符 |
| 2 | USAGE | 命令行参数错误 | 未知子命令、缺必填参数、全局选项写在子命令之后、`init` 的目标已有 `document.toml` 而未加 `--force`、`build` / `verify` 的 `--backend` 给了合法值以外的值 |
| 3 | CONFIG | 项目 / 配置无效 | 找不到项目；规则 ID 不存在；`rules explain`、`build`、`lint` 时项目配置有 error（`lint` 仅当 error 全是配置类 `CFG/`、`ENV/`；`build` 默认不渲染）；`lint --part` 给了不存在的部件 ID；`verify` 的 `--levels` 或 `--require` 级别名拼错 |
| 4 | ENVIRONMENT | 环境前置条件缺失（渲染后端、公式转换器、字体） | `template measure` / `template show` 的文件不存在或不是有效的 `.docx`；`build --keep-going` 时基准模板文件缺失；文件无法访问（是目录、无权限）；`verify --docx` 指向的文件不是有效的 `.docx` |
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
| `--debug` | 内部错误时输出完整堆栈；`build` / `verify` 另多打一行"耗时：…"（第 10、11 节）。 |

**`--format`。** 只有会产生诊断的命令受它影响：`init`（仅出错时）、`profile show` / `diff`、
`rules explain`、`template build` / `check`、`lint`、`build`、`verify`。

- `text`（默认）：每条诊断一行 `位置 [级别] 规则ID: 实际（期望：…；建议：…）`，
  末尾一行 `摘要：N error, N warn, N info`。
- `json`：`{"schema_version": 1, "command": …, "summary": {…}, "diagnostics": [ … ]}`，
  外加命令自己的附加字段（`template check` 的 `unused_styles`；`lint --fix` 的 `fixes_applied` /
  `dry_run`，dry-run 另有 `candidates`，真修另有 `fixed_candidates` / `remaining`；`build` 的 `output` /
  `pdf` / `pages` / `unverified`；`verify` 的 `levels_run` / `unverified` / `backend` / `pages` / `docx` / `pdf`）。
- `github`：GitHub Actions 注解 `::error file=…,line=…::title=规则ID::消息`，供 CI 在源码行上打标。
- 个别命令自己解释这个选项：`profile show` 在 `json` 下输出 JSON，其余两种按 TOML 文本；
  `rules explain` 在 `json` 下输出 JSON，`github` 下按文本；`template build` 在 `json` 下输出
  `{"output": …, "sha256": …}`，其余两种在不用 `--quiet` 时输出一行"已生成"；`build` 在 `json` 下
  输出诊断加四个附加字段，`github` 下只输出注解（没有诊断时是一个空行）。
- `rules export` 的 `--format` 是它**自己的**子命令选项（`json` / `markdown`），与全局选项无关。

**`--quiet`。** 压掉的是提示性行：`init` 的两行、`assets` 文本格式的说明行
（`list` 的"图片依赖（按部件…）"、`deps` 的结论、`check --markdown-only` 的提醒）、`schema export -o` 的
"schema 已导出 → …"、`template measure -o` 的"已写出 …"、`template build` 与 `build` 的"已生成 …"、
`build` 的"未验证 …"、`lint --fix` 的"将修订 / 已修订 …"、`verify` 的"已验证级别：…"与"未验证项："。
结果本身（列表、JSON、测量报告、诊断与摘要行）照常输出。`--format json` / `github` 下这些提示行
本来就不打印。失败信息（如 `build` 的"构建完成，但…"、`lint` 的"项目配置有 error…"、`verify`
的 `--require` 未满足）走标准错误，不受 `--quiet` 影响。

**`--debug`。** 不加时遇到未预期异常会打印"内部错误（请用 --debug 重跑并附以下信息提交 issue）"、
堆栈和异常名，退出码 5。加上后异常直接抛出，由 Python 打印默认堆栈，**进程退出码变为 1**。
没有异常时，`build` 和 `verify` 会在结果后面多打一行"耗时：…"，把一次构建 / 验收拆成五段
分别计时（第 10 节"耗时"、11.7）。它是全局选项，照例写在子命令**之前**
（`docxmgr --debug -C … build`）；写在后面是用法错误，退出 2。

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
现在不会触发。`docx-manager 0.1.0` 共 157 条，其中 114 条 active（`rules list` 默认只列这些，加
`--all` 才列全）：配置层 16 条 `CFG/`，加上 `lint`、`build`、`verify` 在解析、编号、文字检查、
渲染、资产对账与产物 / 版面检查上实际触发的 97 条；其余 43 条 planned。每条规则当前的状态以
`rules list` 与 [error-codes.md](error-codes.md) 为准。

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
  默认级别：error（最低 info）  类别：TEAM  层：profile  可修复：否  状态：active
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
| `project:<document.toml 的绝对路径>:<行号>` | 项目的 `[overrides.rules."AREA/NAME"]` 改了这条规则——写在清单 `document.toml` 的 `[overrides]` 段里。项目层优先级最高；行号对的是该条 `level = …` 所在的行。 |

只要某一层显式写了级别，`来源层` 就算它，哪怕写入的值与上一层相同。profile 层与项目层都精确
到行（[ADR 006](decisions/006-配置与诊断模型.md)）：行号对的是 `level = …` 那一行，文件一改，
行号就跟着变。

**示例 2：内置 profile 把规则关掉。** `examples/sensor-calibration` 用英文基线，CJK 标点规则被关：

```console
> uv run docxmgr -C examples/sensor-calibration rules explain TEXT/QUOTE-STRAIGHT
TEXT/QUOTE-STRAIGHT — 直引号
  生效级别：off
  来源层　：profile:<builtin:en-technical-report.toml>:202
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
`profile:<builtin:zh-technical-report.toml>:228`——想改，就在 `profile-team.toml` 里自己写一条。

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
  来源层　：project:<项目目录>\document.toml:44
  参数　　：{'max_chars': 800}
  核心默认：info（类别 TEAM；最低 info）
```

`<项目目录>` 处打印的是绝对路径，随机器而定。示例 3–6 按上述步骤在 `examples/acceptance-report`
的副本上核对；行号对应本页给出的 `profile-team.toml`（第 10 行 `level = "warn"`）和随包的
`zh-technical-report.toml`（第 228 行 `level = "off"`）。示例 4、6 里的 `:44` 是把覆盖段**紧接在
清单的 `[overrides]` 之后**时 `level = "warn"` 所在的行；写在清单的别的位置，行号就不一样。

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
  来源层　：profile:<builtin:zh-technical-report.toml>:224
  参数　　：{}
  核心默认：error（类别 TEAM；最低 info）
```

来源层说明是 profile 那一层关的（随包的 `zh-technical-report.toml` 第 224 行 `level = "off"`）。
不改随包的 profile，在项目 `document.toml` 的 `[overrides]` 段里覆盖（下面这段紧接在
`[overrides]` 之后）：

```toml
[overrides.rules."TEXT/PLACEHOLDER-TEXT"]
level = "warn"
```

再跑一次，级别由项目层决定，优先级最高：

```console
> uv run docxmgr -C examples/acceptance-report rules explain TEXT/PLACEHOLDER-TEXT
TEXT/PLACEHOLDER-TEXT — 占位/待补文字
  生效级别：warn
  来源层　：project:<项目目录的绝对路径>\document.toml:44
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
空格、占位文字，以及破折号、省略号、数值范围、数值与单位间距、长数字分组、题注编号间距、
段落过长与硬折行等机械性规则，清单见下表）。**默认只报告，不改任何文件。**

哪些规则生效、是什么级别由项目决议决定（6.3）：`off` 的不跑，尚未实现的（planned）也不跑——
所以 `lint` 通过的含义是"已实现的规则都过了"。`build` 不做这些文字规范检查（第 10 节）；
`verify` 的 source 级跑的就是这套检查（第 11 节）。
例如中文基线把 `TEXT/PLACEHOLDER-TEXT` 关成了 `off`，`lint` 就不报"待补 / TODO"这类标记；
想让它报，在项目的 `[overrides.rules]` 里打开即可（6.3 示例 6）。
项目里没有登记进 `[[parts]]` 的 `.md` 文件也会报（`MD/FILE-NOT-IN-MANIFEST`，warn）；
`README.md` 与 `build/`、`templates/`、`.scratch/` 等目录里的不算。

```text
docxmgr lint [--fix] [--dry-run] [--strict] [--part ID]…
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--fix` | 否 | 把**确定性修订**（见下表）写回源文件，随后**重新 lint**、只报告修完还剩什么；剩余有 error 时退出 1。加 `--quiet` 只是不打印"已修订"行，文件照样写。 |
| `--dry-run` | 否 | 只与 `--fix` 搭配：打印将要应用的 unified diff 与候选数，**不写文件**，退出 0。单独给没有作用。 |
| `--strict` | 否 | warn 也算失败：有 warn 时退出 1。 |
| `--part ID` | 否 | 只对 `[[parts]]` 中 `id` 为 ID 的部件跑逐文件检查，可重复给出；ID 不存在时退出 3。编号与交叉引用仍然对全部部件做，跨部件的引用不会因此假报。 |

**文字规范查哪些。** `TEXT/` 下已实现的规则如下。级别是核心默认；"中文基线""英文基线"两列是
两份内置 profile 的覆盖结果（`rules explain` 能告诉你是在哪一行改的，见 6.3），项目还可用
`[overrides.rules]` 再改。

| 规则 | 报什么 | 期望写法 | 中文基线 | 英文基线 | `--fix` |
|---|---|---|---|---|---|
| `TEXT/QUOTE-STRAIGHT` | 直引号 `"…"` | 弯引号 `“…”` | error | off | 会修 |
| `TEXT/PUNCT-FULLWIDTH` | 汉字后的半角 `,` `.` `;` `:` | 全角 `，` `。` `；` `：` | error | off | 会修 |
| `TEXT/SPACE-ZH-EN` | 汉字与拉丁字母之间有空格（数字、单位前后的空格不算） | 不留空格 | error | off | 会修 |
| `TEXT/DOUBLE-SPACE` | 连续多个空格 | 一个空格 | warn | warn | 会修 |
| `TEXT/TRAILING-SPACE` | 行尾空格 | 删除 | warn | warn | 会修 |
| `TEXT/DASH` | 单个 `—` | `——` | error | off | 会修 |
| `TEXT/ELLIPSIS` | `...` 或 `。。。` | `……` | error | off | 会修 |
| `TEXT/RANGE-TILDE` | 量值范围用 `-` 或 `–` 连接（`120-130 mm`） | `120～130 mm` | error | off | 会修 |
| `TEXT/SPACE-UNIT` | 数值与单位之间的空格不合 profile `[text]`（见下） | 见下 | error | error | 会修 |
| `TEXT/NUMBER-GROUPING` | ≥5 位整数没有三位分组（`12345`） | `12,345`；年份（1900–2100）与紧跟在字母、`/`、`.`、`-` 等后面的数字（版本号、文件名、引用键的一部分）不报 | error | error | 不修 |
| `TEXT/CAPTION-SPACING` | 题注里手写的编号与标题之间不是恰好一个空格 | 只查以 `图` / `表` / `附图` / `附表` 开头的题注；正文里的"图4.1"归 `XREF/LITERAL-REF` | error | error | 不修 |
| `TEXT/PARA-LENGTH` | 段落超过 `max_para_chars` 字（默认 400） | 拆段 | off | off | 不修 |
| `TEXT/HARD-WRAP` | 一个段落在源稿里硬折成多行 | 一段一行，利于 diff | info | info | 不修 |
| `TEXT/PLACEHOLDER-TEXT` | `待写`、`待补`、`TODO`、`TBD`、`图2-X` 这类工作标记 | 补全或删除 | off | off | 不修 |
| `XREF/LITERAL-REF` | 手写显示号（`图2.1`、`式（3.1）`） | 交叉引用写 `[@fig:id]` / `[@tab:id]` / `[@eq:id]` / `[@sec:id]` | warn | warn | 不修 |

`TEXT/SPACE-UNIT` 的判据全在 profile 的 `[text]` 里，三组单位三种要求：

- `no_space_after_number`（两份基线都是 `%`、`°`、`′`、`″`、`‰`）前面**不留**空格：`0.5 %` 报，`10%` 不报；
- `space_after_number`（中文基线 `℃`、`°C`；英文基线 `°C`）前面**恰好一个**空格：`25℃` 报；
- `units` 里的一般单位（`mm`、`ms`、`V`……）前面同样**恰好一个**空格：`120ms`、`5cm`、`3.5A` 报，
  `120 ms`、`220 V` 不报，两个空格也报（"多了"）。

数字前面紧挨着字母、数字、`.`、`/` 或 `-` 的不算数值，型号 `FC-3K`、`XY200` 不会中招。
换团队惯例就改 profile 的这三组，不动工具。

**示例 1：干净的项目。** 没有诊断时只有一行摘要；仓库的两套样例都是 0：

```console
> uv run docxmgr -C examples/acceptance-report lint
0 error, 0 warn, 0 info
```

**示例 2：有问题的源稿。** 在 `examples/acceptance-report/body/01_overview.md` 末尾空一行后追加
这几行（标题带手写编号、直引号、半角逗号、连续空格、手写显示号、公式里写了 `\tag`）：

```markdown
### 3.1.1 总体设计 {#sec:design}

本报告采用"双层架构"方案, 包括感知与决策两层。  这里有两个空格。系统构成如图2.1所示。

$$ y = ax^2 \tag{1} $$
```

```console
> uv run docxmgr -C examples/acceptance-report lint
body/01_overview.md:44 [error] MD/HEADING-NUMBER-HANDWRITTEN: 手写标题编号：'3.1.1 总体设计'（期望：只写标题文字，编号自动生成；建议：改为 # 总体设计 {#sec:id}）  ⟪3.1.1 总体设计⟫
body/01_overview.md:46 [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  这⟫
body/01_overview.md:46 [error] TEXT/PUNCT-FULLWIDTH: 中文句子里用了半角标点：'案,'（建议：改为全角 ，；：！？）  ⟪案,⟫
body/01_overview.md:46 [error] TEXT/QUOTE-STRAIGHT: 直引号：'"双层架构"'（期望：弯引号 “…”；建议：改为中文弯引号（可 --fix））  ⟪"双层架构"⟫
body/01_overview.md:46 [warn] XREF/LITERAL-REF: 手写显示号：'图2.1'（期望：交叉引用写 [@fig:id] / [@tab:id] / [@eq:id] / [@sec:id]；建议：改为 [@…] 引用（重排后显示号会自动同步））  ⟪图2.1⟫
body/01_overview.md:48:13 [error] MATH/TAG-NOT-ALLOWED: 手写公式编号 \tag{}：'$$ y = ax^2 \\tag{1} $$'（建议：删除 \tag，用 $$ {#eq:id}）  ⟪$$ y = ax^2 \tag{1} $$⟫

摘要：4 error, 2 warn, 0 info
```

怎么读：

- 位置是 `文件:行[:列]`，每条诊断都带行号。块级规则（标题、公式、词法）报到所在行，公式里的
  `\tag` 还带列；文字类规则（`TEXT/`、`XREF/LITERAL-REF`）报到所在**段落的首行**——多行段落里
  不一定是命中的那一行，再拿行尾 `⟪…⟫` 里的原文片段去搜。诊断按位置、规则 ID 排序。
- 级别来自项目决议：`TEXT/DOUBLE-SPACE`、`XREF/LITERAL-REF` 默认 warn，其余四条是 error，
  所以摘要 `4 error, 2 warn`，退出 1。

**示例 3：`--strict`。** 只有 warn 时默认退出 0，加 `--strict` 退出 1，输出不变。把上面追加的
内容换成一句带连续空格的话（同样先空一行，再写 `本段末尾有连续空格。  完。`）：

```console
> uv run docxmgr -C examples/acceptance-report lint
body/01_overview.md:44 [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  完⟫

摘要：0 error, 1 warn, 0 info
> uv run docxmgr -C examples/acceptance-report lint --strict
body/01_overview.md:44 [warn] TEXT/DOUBLE-SPACE: 连续多个空格  ⟪。  完⟫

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
body/01_overview.md:44 [error] MD/HEADING-NUMBER-HANDWRITTEN: 手写标题编号：'3.1.1 总体设计'（期望：只写标题文字，编号自动生成；建议：改为 # 总体设计 {#sec:id}）  ⟪3.1.1 总体设计⟫
…（其余诊断同示例 2，共 6 条）

摘要：4 error, 2 warn, 0 info
将修订 1 个文件（6 条诊断中可自动修的部分）
```

diff 在前，诊断与摘要在后，最后一行 `将修订 N 个文件（M 条诊断中可自动修的部分）`（M 是 error 与
warn 的总数；`--quiet` 不打印），退出 0。`--format json` 下不打印 diff，输出是纯 JSON，多出
`fixes_applied`（此时恒为 0）、`dry_run`（`true`）与 `candidates`（候选数）三个字段。

确认无误后去掉 `--dry-run` 才真正写入。写入之后 `lint` 会**重新跑一遍**，报告的是修完还剩什么，
不是修前的清单；剩余有 error 时退出 1：

```console
> uv run docxmgr -C examples/acceptance-report lint --fix
body/01_overview.md:46 [warn] XREF/LITERAL-REF: 手写显示号：'图2.1'（期望：交叉引用写 [@fig:id] / [@tab:id] / [@eq:id] / [@sec:id]；建议：改为 [@…] 引用（重排后显示号会自动同步））  ⟪图2.1⟫

摘要：0 error, 1 warn, 0 info
已修订 1 个文件；剩余 0 error, 1 warn
```

6 条诊断里 5 条能自动修的都修掉了，剩下的手写显示号要人改，所以还有 1 条 warn，退出 0。
`--format json` 下这一步的附加字段是 `fixes_applied`（改动文件数）、`dry_run`（`false`）、
`fixed_candidates`（修前的 error 与 warn 总数）与 `remaining`（修后剩余的 error 数）。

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
| `MD/BOM` | 删掉文件开头的 UTF-8 BOM。 |
| `MD/TAB` | 制表符 → 一个空格。 |
| `TEXT/SPACE-ZH-EN` | 删掉"汉字␣拉丁字母"之间的空格；只动汉字与字母之间，不碰数字、单位前后的空格。 |
| `TEXT/DASH` | 单个 `—` → `——`。 |
| `TEXT/ELLIPSIS` | `...` → `……`。 |
| `TEXT/RANGE-TILDE` | 量值范围里的 `-` / `–` → `～`（`120-130 mm` → `120～130 mm`）。 |
| `TEXT/SPACE-UNIT` | 按 profile `[text]` 的三组单位改数值与单位之间的空格：`no_space_after_number` 前的删掉，`space_after_number` 与 `units` 前的补成恰好一个。 |

永远不碰：围栏代码块、行内公式 `$…$`、HTML 注释、链接与图片语法（连同其后的 `{#id …}`
属性块）、URL、行内代码；行间公式块 `$$…$$` 里只删 `\tag{…}`，别的一律不动。手写显示号这类
需要人判断的问题不自动改——好在真修之后 `lint` 会自己再跑一遍，剩余清单直接就在输出里。

`rules list`（默认只列 active）里带 `fix` 标记的规则目前共 15 条，上表就是全部 15 条：标了
可修复的规则 `--fix` 都真会修，有元测试守着（标了 `fix` 却没有实现的规则会让测试失败）。
需要人判断的不标可修复、也不自动改：手写显示号（`XREF/LITERAL-REF`）、长数字分组
（`TEXT/NUMBER-GROUPING`）、题注编号间距（`TEXT/CAPTION-SPACING`）、硬折行与段落过长，
以及旧式嵌入 `![[路径]]`（`MD/LEGACY-EMBED`——改写需要题注文字与稳定 ID，无法从路径确定）。

**示例 5：`--part`。** 只看某一章：

```console
> uv run docxmgr -C examples/acceptance-report lint --part ch-overview
…（只列 ch-overview 这一个部件的诊断）
> uv run docxmgr -C examples/acceptance-report lint --part nope
错误：未找到部件 ['nope']
```

ID 取自 `document.toml` 的 `[[parts]].id`，可重复给出（`--part abstract --part ch-results`）。
后一条退出 3。

**示例 6：机械性规则。** 在 `examples/acceptance-report/body/01_overview.md` 末尾空一行后追加
下面几行（量值范围、单位间距、长数字、破折号、省略号各错一处，再加一个手写编号的图题）：

```markdown
## 补充说明 {#sec:extra}

测量范围为 120-130 mm，环境温度 25 ℃，耗时 120ms，共 12345 个采样点—全部有效...详见记录。

![图4.1采样点分布](../assets/sample.svg){#fig:dist}
```

```console
> uv run docxmgr -C examples/acceptance-report lint --part ch-overview
body/01_overview.md:46 [error] TEXT/DASH: 中文破折号应为两个：'—'（期望：——；建议：把单个 — 改为 ——）  ⟪12345 个采样点—全部有效...详见记⟫
body/01_overview.md:46 [error] TEXT/ELLIPSIS: 中文省略号应为'……'：'...'（期望：……；建议：把 ... 或 。。。 改为 ……）  ⟪ 个采样点—全部有效...详见记录。⟫
body/01_overview.md:46 [error] TEXT/NUMBER-GROUPING: ≥5 位整数应用英文逗号每三位分组：'12345'（期望：12,345）  ⟪时 120ms，共 12345 个采样点—全部有效⟫
body/01_overview.md:46 [error] TEXT/RANGE-TILDE: 量值范围应用'～'：'120-130 mm'（期望：120～130；建议：把 - 或 – 改为 ～）  ⟪测量范围为 120-130 mm，环境温度 25 ℃⟫
body/01_overview.md:46 [error] TEXT/SPACE-UNIT: 数值与单位 ms 之间应有一个空格：'120ms'（期望：120 ms）  ⟪度 25 ℃，耗时 120ms，共 12345 个⟫
body/01_overview.md:48 [error] TEXT/CAPTION-SPACING: 题注编号与标题之间应恰好一个空格：'图4.1采'（期望：图4.1 标题）  ⟪图4.1采样点分布⟫
body/01_overview.md:48 [warn] XREF/LITERAL-REF: 手写显示号：'图4.1'（期望：交叉引用写 [@fig:id] / [@tab:id] / [@eq:id] / [@sec:id]；建议：改为 [@…] 引用（重排后显示号会自动同步））  ⟪图4.1⟫

摘要：6 error, 1 warn, 0 info
```

怎么读：行尾 `⟪…⟫` 给出命中处前后各 10 个字符；同一段里每条规则只报第一处（这一段再写一个
`130-140 mm` 也不会多报一条）。`25 ℃` 是对的，不报。其中破折号、省略号、范围连接号、单位间距
四条 `--fix` 会修——`--fix --dry-run` 的 diff 把中间那句改成
`测量范围为 120～130 mm，环境温度 25 ℃，耗时 120 ms，共 12345 个采样点——全部有效……详见记录。`
——长数字分组、题注编号间距、手写显示号要自己改。

**退出码。**

| 码 | 何时 |
|---|---|
| 0 | 没有 error（`--strict` 时也没有 warn）。`--fix --dry-run` 不写文件，退出 0；`--fix` 真修之后以**重新 lint** 的结果为准。 |
| 1 | 有 error 级诊断；`--strict` 下有 warn；`--fix` 真修后仍有 error。 |
| 3 | 不在项目内；项目加载不了；error **全部**是配置类（`CFG/`、`ENV/`），此时不进入 `--fix`；`--part` 给了不存在的部件 ID。 |

配置类 error（模板哈希不符、清单不合 schema……）说明配置没弄对，源稿的检查结果本身不可信，所以
这种情况下 `lint` 与 `build`、`rules explain` 一致：退出 **3**，也不去改任何文件。配置 error 与
内容 error 混在一起时仍是 1，源稿的诊断照常给出。把 `my-report\document.toml` 里 `[template]
sha256` 改掉几位即可复现（最后一行走标准错误）：

```console
> uv run docxmgr -C my-report lint
<项目目录>\document.toml [error] CFG/TEMPLATE-HASH-MISMATCH: 基准模板 <项目目录>\templates\base.docx 的 sha256 为 9f70c47b68c2…，与清单登记的 000000000000…不符（母版被替换或损坏）（期望：…；建议：若确属有意更换模板，请更新清单 sha256 并记录来源与版本）

摘要：1 error, 0 warn, 0 info
错误：项目配置有 error，lint 结果不可信（先修配置）
```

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
由 [`lint`](#9-docxmgr-lint源稿级检查) 负责——`build` 退出 0 不代表文字规范通过。要把源稿、
产物、版面一次验完，用 [`verify`](#11-docxmgr-verify三级验收)（第 11 节）。

**还要知道的五件事。**

- **目录是域。** DOCX 里的目录要在 Word 中按 F9（或"更新目录"）才显示条目；`--pdf` 走 Word
  后端时已自动刷新，走 LibreOffice 则没有（见上）。`build` 不会把刷新结果写回 `.docx`——这是
  有意的，原因与交付前的处理见 11.6。
- **不写半成品。** 先写 `build/<名字>.tmp.docx`，整份文档生成成功后才改名覆盖；渲染中途崩溃
  不会损坏上一次的产物。
- **`--pdf` 成功时多写一个构建记录。** `build --pdf` 在 `build/` 里除了 DOCX 与 PDF，还会写
  `build/<名字>.build.json`（后端、页数、两个文件的 sha256、五段耗时），供之后不带 `--build`
  的 `verify` 核实"这份 PDF 是谁渲染的"（11.3）。它和产物一样不进 Git（`build/` 已被忽略）；
  渲染失败时不写，旧 PDF 也原样保留。
- **可选依赖。** SVG 图需要 `resvg-py`（`uv sync --extra svg`）生成 PNG 后备，公式需要 Office
  自带的 `MML2OMML.XSL`（找到的途径：环境变量 `DOCXMGR_MML2OMML_XSL` → 注册表里的 Word 安装
  位置 → `Program Files` 下的 Office 目录）。只有文档里真有公式才会去找它——**没有公式的文档
  在没装 Office 的机器上照样能构建**。缺了分别报 `ASSET/CONVERTER-MISSING`、`MATH/NO-BACKEND`
  （每个公式一条、带位置，另有一条环境级的写明怎么修），都是 error 级诊断，所以退出 1 而不是 4。

**耗时。** 加全局选项 `--debug` 时，`build` 在"已生成 …"后多打一行，把这次构建拆成五段分别
计时（单位毫秒）：

```console
> uv run docxmgr --debug -C examples/acceptance-report build --pdf
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\acceptance-report.docx 与 PDF（word，11 页）
耗时：解析 17.6 · 素材 5.7 · 生成 805.4 · 写出 9833.9 · 验收 0 ms（共 10662.6）
> uv run docxmgr --debug -C examples/sensor-calibration build
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\sensor-calibration.docx
耗时：解析 9.7 · 素材 3.4 · 生成 435.6 · 写出 68.1 · 验收 0 ms（共 516.8）
```

| 段 | 计的是什么 |
|---|---|
| `parse` 解析 | 读源稿、解析、生成编号与交叉引用 |
| `assets` 素材 | 读图片、SVG 转 PNG 后备 |
| `render` 生成 | 把中立模型落成 DOCX（OMML 公式、表格、图片……） |
| `write` 写出 | 写 `.docx`，加上 PDF 渲染——Word 渲染算在这一段，通常是最大的一段（对比上面带与不带 `--pdf` 的两次） |
| `verify` 验收 | 三级验收；只有 `verify` 命令才有数，`build` 里恒为 0 |

素材处理嵌在生成里面，报告时已从"生成"里扣掉；括号里的"共"**就是五段相加**，不是另外掐表
得出的墙钟时间，所以它比整条命令实际跑的时间短——加载项目、Python 启动等开销不在任何一段
里。拿上面第二条的实际运行对比：五段之和 565 ms，整条命令（含 `uv run`）约 1.2 s。各段数字
每次都不一样，量级才是有用的信息。`--quiet` 会压掉这一行；`--format json` 下改出 `timings_ms`
字段（段名 `parse` / `assets` / `render` / `write` / `verify` 加 `total`），构建记录
`build/<名字>.build.json` 里也有同名的 `timings_ms`。

## 11. `docxmgr verify`：三级验收

**用途。** 按 [ADR 005](decisions/005-三级验收与后端标注.md) 把验收分成三级，**各自独立、分开
报告、互不替代**：`source`（源稿级）复用 `lint` 的全部检查，回答"稿子合不合规范"；`docx`
（产物级）打开构建出的 `.docx` 直接检查 OOXML 结构，回答"渲染器有没有把稿子正确落成 Word
文档"；`pdf`（版面级）对**已知后端**导出的 PDF 做版面检查，回答"分页之后的版面对不对"。源稿
过了不代表产物没问题，产物结构对了也不代表版面没问题——三级各有各的盲区，谁也不能替谁。
报告末尾始终有一栏**"未验证项"**，写明哪一级因为什么原因没有执行（见 11.3）。

默认只读，不改任何文件；加 `--build` 时先按 `build` 的流程重建产物（会覆盖 `build/` 里的旧文件）。

```text
docxmgr verify [--levels LEVELS] [--build] [--pdf] [--backend {word,libreoffice,auto}]
               [--docx DOCX] [--pdf-file PDF] [--require LEVEL[:BACKEND]]… [--strict]
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--levels LEVELS` | 否 | 要跑的级别，逗号分隔：`source` / `docx` / `pdf`，默认 `source,docx`。没列出的级别进"未验证项"；写了不认识的级别名退出 3。 |
| `--build` | 否 | 先构建，再验收刚生成的产物（等同先跑一次 `build`）。不带它时验收 `build/` 里**已有**的产物。见 11.4。 |
| `--pdf` | 否 | 与 `--build` 搭配：构建时同时导出 PDF。**只管出文件，不会把 `pdf` 加进 `--levels`**——要跑 pdf 级仍须写 `--levels source,docx,pdf`。不带 `--build` 时没有任何作用。 |
| `--backend {word,libreoffice,auto}` | 否 | 渲染后端，默认 `auto`（Word 优先，见第 10 节"PDF 后端"）。**只在 `--build --pdf` 时有意义**：决定由谁导出。不带 `--build` 时它**不构成**来源声明——报告里的后端永远是事实，不是你说的话（见 11.3"后端名从哪来"）。 |
| `--docx DOCX` | 否 | 验收指定的 `.docx`，路径相对**当前目录**。默认 `<项目目录>/build/<project-id>.docx`。文件存在但不是有效的 `.docx` 时退出 4。 |
| `--pdf-file PDF` | 否 | 验收指定的 PDF，路径相对当前目录。默认与 DOCX 同目录同名的 `.pdf`。 |
| `--require LEVEL[:BACKEND]` | 否 | 要求某一级必须被验证过，否则退出 1；可重复。带后端名（如 `pdf:word`）时还要求实际后端一致。见 11.5。 |
| `--strict` | 否 | warn 也算失败：有 warn 时退出 1。 |

`--quiet`、`--format` 是全局选项，照例写在 `verify` **之前**（`docxmgr --quiet -C … verify`）；
写成 `docxmgr verify --quiet` 是用法错误，退出 2。

### 11.1 三级各查什么

| 级别 | 看什么 | 查什么 | 规则 |
|---|---|---|---|
| `source` | Markdown 源稿 + 清单 + profile | `lint` 的全部检查（第 9 节），外加加载项目时的配置诊断 | `MD/`、`STRUCT/`、`XREF/`、`MATH/`、`TEXT/`、`CFG/`… |
| `docx` | `.docx` 包里的 `word/document.xml`、`word/styles.xml`、页脚与关系部件 | profile 映射的样式都在、用到的段落样式都有映射；逐段查空段堆叠、软回车、直接字符格式、文本上下标；三线表线宽与表头重复；公式数、SVG 图数与源稿对账；目录域、页码域；纸张与页边距；eastAsia 字体；外部关系；残留修订与批注；题注与图表相邻 | 16 条 `DOCX/` + `PDF/TABLE-SPLIT` |
| `pdf` | PDF 的页、文字与字体对象 | 页数（只记录）；空白页（既无文字也无图）；孤标题；用了期望集合之外的字体（字体回退） | `PDF/PAGE-COUNT`、`PDF/BLANK-PAGE`、`PDF/ORPHAN-HEADING`、`PDF/FONT-UNEXPECTED` |

三级各有各的坐标，合并成一张清单、按 **source → docx → pdf** 的顺序排，不按级别分段——
哪一级查出了什么，看位置的前缀与规则 ID 的前缀：

| 级别 | 位置写成 | 例 |
|---|---|---|
| source | `文件:行[:列]` | `body/01_overview.md:46` |
| docx | `docx:<OOXML 部件>[#<xpath>]` | 段落 `docx:word/document.xml#/w:document/w:body/w:p[21]`、表格 `…/w:tbl[2]`、样式 `docx:word/styles.xml#/w:style[@w:styleId="BodyText"]`、目录域 `docx:word/document.xml#//w:instrText[contains(., "TOC")]`；文档级 / 关系级的检查只给部件，如 `docx:word/document.xml`、`docx:word/media/` |
| pdf | `pdf:page<页码>` | `pdf:page1`；空白页、孤标题是哪一页就报哪一页 |

版面级的空白页与孤标题**每页一条**诊断。默认级别：产物级多数是 error，`DOCX/UNMAPPED-STYLE`、
`DOCX/PAGE-FIELD`、`DOCX/EASTASIA-FONT` 与 `PDF/TABLE-SPLIT` 是 warn；版面级的页数是 info，
其余 error。项目可以照 6.3 的办法调级别。

产物级是拿 `.docx` 与**源稿**对账的，所以拿一份不是由这份源稿生成的 Word 文档来验（或者忘了
重新构建），缺什么会逐项报出来。版面级目前实现的只有上表 4 条；
`PDF/CAPTION-SEPARATED`、`PDF/EQUATION-SPLIT`、`PDF/OUT-OF-MARGIN`、`PDF/FONT-NOT-EMBEDDED`
已登记、尚未实现，**"pdf 级通过"不等于版面全对**（第 15 节）。

### 11.2 示例

**示例 1：三级全跑。** 前提是 `build/` 里已有 DOCX、PDF，以及生成这份 PDF 的那次
`build --pdf` 留下的构建记录（`build/<id>.build.json`；没有产物先 `build --pdf`，或按 11.4
加 `--build`）。下面两份就是那样生成的：

```console
> uv run docxmgr -C examples/acceptance-report verify --levels source,docx,pdf --backend word
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 11 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，11 页）
> uv run docxmgr -C examples/sensor-calibration verify --levels source,docx,pdf --backend word
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 4 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，4 页）
```

两套样例三级都是 0 error：源稿级一条都没有，仅有的两条 info 一条是产物级的目录占位（11.6），
一条是版面级的页数记录；两条命令都退出 0。`已验证级别：` 一行列出真正执行了的级别，括号里是
后端与页数；没有"未验证项"行，就是要求的级别全都验了。

这里的 `--backend word` 其实没有起作用：不带 `--build` 时它只是被忽略（11.3）。PDF 是谁渲染
的，verify 是从构建记录里读出来、并用两个文件的指纹核对过的。把记录删掉再跑同一条命令，
pdf 级就不验了（11.3）。

**示例 2：默认只跑前两级。** 不给参数时 pdf 级不跑，报告里如实说明：

```console
> uv run docxmgr -C examples/acceptance-report verify
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：0 error, 1 warn, 1 info
已验证级别：source, docx
未验证项：
  - pdf 级（未要求）
```

退出 0。哪怕 `build/` 里明明躺着一份 PDF，默认也不会去验它：pdf 级要么显式写进 `--levels`，
要么由 `--build --pdf` 现场生成。只要 pdf 级没执行，就附带一条 `PDF/NOT-VERIFIED`（warn）——
这是 ADR 005 要求的诚实标注：没验过的级别不许在报告里装作验过。

**示例 3：改了稿忘了重新构建。** 第 14 节新建的 `my-report` 构建过一次之后，在
`body/01_overview.md` 末尾追加一小节，带一个行内公式和一个行间公式（`设 $x = 1$，则` 与
`$$ y = x^2 $$ {#eq:extra}`），不重新构建直接 `verify`：

```console
> uv run docxmgr -C my-report verify
docx:word/document.xml [error] DOCX/OMML-COUNT: OMML 公式 3 个，源稿公式 5 个（期望：相等）
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：1 error, 1 warn, 1 info
已验证级别：source, docx
未验证项：
  - pdf 级（未要求）
```

源稿级没有问题（新加的公式写法是对的），产物级却发现 `.docx` 里还是 3 个公式、源稿已有 5 个：
产物过期了。退出 1。加 `--build` 重建后再验就恢复 0 error（11.4）。

**示例 4：验一份对不上的 `.docx`。** `--docx` 可以指向任意一份 `.docx`。拿基准模板本身来验，
产物级把缺的东西逐项报出来，退出 1：

```console
> uv run docxmgr -C examples/acceptance-report verify --levels docx --docx examples/acceptance-report/templates/base.docx
docx:word/document.xml [error] DOCX/IMAGE-EMBEDDED: 原生 SVG 数 0，源稿 SVG 图 1（期望：相等）
docx:word/document.xml [error] DOCX/OMML-COUNT: OMML 公式 0 个，源稿公式 13 个（期望：相等）
docx:word/document.xml [error] DOCX/TOC-FIELD: 产物没有 TOC 域（目录是手敲的或缺失）
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/media/ [error] DOCX/IMAGE-EMBEDDED: 源稿有 SVG 但 word/media 没有 .svg 部件

摘要：4 error, 1 warn, 0 info
已验证级别：docx
未验证项：
  - source 级（未要求）
  - pdf 级（未要求）
```

`--docx` 指向的文件不存在不算错误：docx 级进未验证项
（`docx 级（no-such.docx 不存在；加 --build）`），退出码不受影响；文件在但打不开（比如给了个
PDF）才退出 4。没有 `.docx` 可指时，`PDF/NOT-VERIFIED` 也没有位置，仍写成 `-`。

### 11.3 "未验证项"与后端标注

**"未验证项"不是失败，是说明。** 只要它不是 `--require` 点名的级别，就不影响退出码；但报告
永远不会把它瞒掉。会遇到的说法：

| "未验证项"里的文字 | 什么时候出现 | 怎么消掉 |
|---|---|---|
| `source 级（未要求）`、`docx 级（未要求）`、`pdf 级（未要求）` | `--levels` 没有列这一级 | 需要就加进 `--levels` |
| `docx 级（<名字>.docx 不存在；加 --build）` | 没有 `--build`，而 `build/` 里没有产物 | 先 `build`，或加 `--build` |
| `pdf 级（无 PDF；加 --build --pdf）` | 要求了 pdf 级，PDF 文件不存在，也不是"本次渲染失败" | 加 `--build --pdf`，或先 `build --pdf` |
| `pdf 级（PDF 渲染（<原因>）；build/ 里的旧 PDF 不作为本次验收证据）` | `--build --pdf` 时渲染失败，PDF 没生成。`<原因>` 是后端自己报的错（如 `无可用渲染后端。libreoffice: RenderBackendError: 未找到 LibreOffice（soffice）`），随情形而变。`build/` 里若留着上一次的 PDF，它**不会被验**，原样保留 | 装后端，或换 `--backend`（第 10 节"PDF 后端"） |
| `pdf 级（PDF 是上一次构建的版面：DOCX 已重新生成而 PDF 未更新——加 --build --pdf 重新导出）` | 不带 `--build`。PDF 与记录里的 `pdf_sha256` 对得上，但 DOCX 已被重新生成过（改了稿只 `build`、没带 `--pdf`）——这份 PDF 是旧版面 | `build --pdf`，或 `verify --build --pdf` |
| `pdf 级（有 PDF 但未知渲染后端——按 ADR 005 不能把未知来源的 PDF 当验收证据）` | PDF 在，但既不是本次 `--build` 生成的，也没有能对上的构建记录（`build/<id>.build.json` 不存在，或记录里的 `pdf_sha256` 与这份 PDF 对不上） | 用 `--build --pdf` 重新生成；或确认这份 PDF 就是那次 `build --pdf` 留下的（没被换过） |
| `pdf 级（缺 pypdfium2：uv sync --extra pdf）` | 有 PDF、有后端，但读不了 PDF | `uv sync --extra pdf` |

这张表里的每一条都只进"未验证项"，不产生诊断——例外是 pdf 级没跑时的那条
`PDF/NOT-VERIFIED`（warn，位置在 `docx:word/document.xml`）。"没跑"包括渲染失败，所以
`--strict` 对它有效；`--require pdf…` 则在每一种"pdf 没验"的情形下都退出 1。

刚 `init` 完、还没有产物的项目直接 `verify`：

```console
> uv run docxmgr -C my-report verify --levels source,docx,pdf
- [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）

摘要：0 error, 1 warn, 0 info
已验证级别：source
未验证项：
  - docx 级（equip-acceptance.docx 不存在；加 --build）
  - pdf 级（无 PDF；加 --build --pdf）
```

退出 0：要求了三级，实际只验了 source 一级，另两级如实列为未验证。想让它在这种情况下失败，
用 `--require docx --require pdf`（退出 1）或 `--strict`（因为有 warn，退出 1）。

没有渲染后端时（在装有 Word 的机器上请求 LibreOffice，并把它从 `PATH` 与默认安装目录里藏起来）。
`build/` 里有没有上一次留下的 PDF，结果都一样：

```console
> uv run docxmgr -C my-report verify --build --pdf --levels source,docx,pdf --backend libreoffice
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：0 error, 1 warn, 1 info
已验证级别：source, docx
未验证项：
  - pdf 级（PDF 渲染（未找到 LibreOffice（soffice））；build/ 里的旧 PDF 不作为本次验收证据）
```

DOCX 已重建，pdf 级没验，未验证项里带着真实原因。这条命令**退出 0**（没有 error，只有一条
warn）；"要了 PDF 而没出"要挡住流程，用 `--require pdf`（或 `--require pdf:libreoffice`、
`--require pdf:word`）或 `--strict`，都退出 1。`build/` 里上一次的 PDF 与构建记录一个字节都
不会动（H9），也不会被拿来充数。不带 `--backend`（`auto`）时两个后端会各试一次，`<原因>` 里
用"；"列出各自的报错。

**后端名从哪来。** pdf 级只验"已知后端"的 PDF，而报告里的后端**永远是事实，不是你说的话**。
`--backend` 只在 `--build --pdf` 时是"用谁渲染"；不带 `--build` 时它不构成来源声明。三种情形：

| 情形 | 报告里的后端 | pdf 级 |
|---|---|---|
| 本次渲染成功（`--build --pdf`） | 实际使用的后端 | 验 |
| 本次渲染失败（`--build --pdf`） | 无 | 不验：未验证项带真实原因，旧 PDF 不作数 |
| 没有 `--build` | 看 `build/<id>.build.json`：`backend` 字段 | 找到一份**自认是这份 PDF** 的记录，且 **PDF 与 DOCX 两个指纹都对得上**才验；找不到这样的记录或 PDF 对不上 → "未知渲染后端"；PDF 对得上、但记录里那份 DOCX 已被重新生成 → "上一次构建的版面"。两种都不验 |

构建记录是 `build --pdf` 成功时写出的（先写 `build/<id>.tmp.build.json` 再改名，不落半截 JSON；
写失败不影响产物，只在 `build` 的 `--format json` 里多一条未验证项）。所以**想验现成的 PDF，
就用生成它的那次 `build` 留下的记录**；手工放进 `build/` 的、或被换过的 PDF 一律按未知来源
处理——加不加 `--backend word` 都一样。接着 11.2 示例 1，把 `build/acceptance-report.build.json`
删掉再验，`--backend word` 就不再被采信：

```console
> uv run docxmgr -C examples/acceptance-report verify --levels source,docx,pdf --backend word
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：0 error, 1 warn, 1 info
已验证级别：source, docx
未验证项：
  - pdf 级（有 PDF 但未知渲染后端——按 ADR 005 不能把未知来源的 PDF 当验收证据）
```

退出 0；加 `--require pdf` 退出 1。往 PDF 末尾追加一个字节（文件被换过）也是同样的结果。

记录核对的是**两个**指纹，所以改了稿只 `build`、没带 `--pdf` 时，旧 PDF 与旧记录虽然还对得
上，DOCX 却已经是新的了——verify 认得出这份 PDF 是旧版面（11.2 示例 3 里那个 `my-report`，
同样在 `body/01_overview.md` 末尾追加一小节，但这次只跑 `build`）：

```console
> uv run docxmgr -C my-report verify --levels source,docx,pdf
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：0 error, 1 warn, 1 info
已验证级别：source, docx
未验证项：
  - pdf 级（PDF 是上一次构建的版面：DOCX 已重新生成而 PDF 未更新——加 --build --pdf 重新导出）
```

退出 0；`--require pdf` 与 `--strict` 都退出 1。重新 `build --pdf` 后恢复可验。

**记录描述的是"那一份"PDF，不是"长这样的任意一份"。** 不带 `--build` 时，verify 先在 PDF
旁边找记录（把扩展名换成 `.build.json`），再在 `--docx` 所指的文件旁边找；找到的记录还必须
**自认是眼前这份 PDF**——记录里的 `pdf` 路径与它是同一个文件——才拿来核对指纹。所以：

- 用 `verify --build --docx build/custom.docx --pdf-file build/custom.pdf --pdf` 构建时，记录写成
  `build/custom.build.json`，之后照原样指定这两个路径就能验；`--docx` 指到别处、`--pdf-file`
  仍指向 `build/` 里那份有记录的 PDF，也能验。
- 但把 PDF **复制**到别处（哪怕一个字节都没变）再让 `--pdf-file` 指向它，验不了：它没有自己的
  记录，旁边那份记录说的是原来那一份，对不上号——报"未知渲染后端"。这是有意的：否则任何
  一份"长得像"的 PDF 都能借别人的记录通过验收。

### 11.4 `--build`：先构建再验收

`verify --build` 等于先跑一次 `build`，再验收刚生成的产物。与单独跑 `build` 的差别：

- 没有"已生成 …"那行；产物路径在 `--format json` 的 `docx` / `pdf` 字段里。
- **没有 `--keep-going` 那道闸门**：项目配置有 error（如模板哈希不符）时，`build` 默认拒绝构建、
  退出 3；`verify --build` 照样重建并覆盖 `build/` 里的 DOCX，最后因为 error 退出 1。要保护上
  一次的有效产物，先单独跑 `build`。
- `--build --pdf` 没有可用的渲染后端时不退出 1（11.3；加 `--require pdf` 或 `--strict` 才退出 1）；
  `build --pdf` 退出 1。
- 没有 `build` 的 `-o`；要换输出位置用 `--docx` / `--pdf-file`，此时 `--build` 会构建到这两个路径。

示例 3 里过期的产物，用一条命令重建并三级全验：

```console
> uv run docxmgr -C my-report verify --build --pdf --levels source,docx,pdf --backend word
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 5 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，5 页）
```

**`--pdf` 不等于 `--levels …,pdf`。** 只写 `--build --pdf`，PDF 会生成，pdf 级却不跑：

```console
> uv run docxmgr -C examples/acceptance-report verify --build --pdf --backend word
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：0 error, 1 warn, 1 info
已验证级别：source, docx（后端 word，11 页）
未验证项：
  - pdf 级（未要求）
```

`--pdf` 的帮助文字写的是"同时导出 PDF 并跑 pdf 级"，与实际不符（第 15 节）；要跑 pdf 级请
显式写 `--levels source,docx,pdf`。

### 11.5 `--require`：把验收变成门槛

```console
> uv run docxmgr -C examples/acceptance-report verify --levels source,docx,pdf --backend word --require pdf:word
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 11 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，11 页）
> uv run docxmgr -C examples/acceptance-report verify --levels source,docx,pdf --backend word --require pdf:libreoffice
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 11 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，11 页）
错误：要求 pdf 级由 libreoffice 验证，实际后端 word
```

第一条退出 0；第二条退出 1：检查本身全部通过，报告一字不差，只是 `--require` 没满足，多出
一行 `错误：`（走标准错误，`--quiet` 也压不掉）。级别根本没执行时是另一种措辞：

```console
> uv run docxmgr -C examples/acceptance-report verify --require pdf
…（报告同 11.2 示例 2）
错误：要求验证 pdf 级，但未执行：['pdf 级（未要求）']
```

同样退出 1。几种写法：

| 写法 | 含义 |
|---|---|
| `--require docx` | 这一级必须执行过，不看后端 |
| `--require pdf` | pdf 级必须执行过，谁导出的都行 |
| `--require pdf:word` | pdf 级必须执行过，**且**后端是 Word——交付前的门槛 |
| `--require source --require docx` | 可重复，全部满足才退出 0；没有渲染后端的 CI 机器用这个 |

两个细节：`--require` 点名的级别不在 `--levels` 里时不会自动补跑，直接判失败；级别名拼错
（`--require nope`）退出 3，但报告照常出——它是检查全部跑完之后才校验的，不像 `--levels`
拼错那样立刻退出（第 15 节）。

### 11.6 目录是有意保留的占位：交付 `.docx` 前按 F9

示例 1 里那条 `DOCX/TOC-FIELD` info 每次都会出现，它不是缺陷，是一个有意的取舍。

`.docx` 里的目录是一个 TOC 域，域里现在只有一行占位文字"（目录在 Word 中打开后按 F9 更新）"。
Word 后端导出 PDF 时会在内存里把全部域与目录刷新（所以 PDF 的目录是完整的），但**不把刷新
结果写回 `.docx`**：Word 一保存就会重写整个样式表——`styleId` 变成 `a1`、`14` 这样的内部编号，
样式名被本地化成"书目1"，没用到的样式被删掉，还会插入空段——python-docx 写出的干净结构
就此被破坏，verify 会立刻报出 7 条。这正是 [ADR 007](decisions/007-来稿回收三通道.md) 说的
"Word 重写 XML"的有损面。两害相权，选择让 `.docx` 保留渲染器写出的 OOXML。

代价是交付 `.docx` 之前要多做一步：**在 Word 里打开，Ctrl+A → F9（更新全部域与目录），保存**。
只交付 PDF 的话不需要——Word 后端导出时已经刷新过了。`DOCX/TOC-FIELD` 本身是 error 级：产物
里没有 TOC 域（目录是手敲的或缺失）时才报 error，示例 4 就是；目录是这种占位时，`verify` 只记
**info**，并把这一步写在建议里。

LibreOffice 后端连 PDF 里的目录也不刷新——占位文字会原样留在 PDF 里，这种 PDF 只适合快速预览
版式，不能当交付件（第 10 节"PDF 后端"）。

### 11.7 退出码、`--format` 与 `--quiet`

| 码 | 何时 |
|---|---|
| 0 | 没有 error（`--strict` 时也没有 warn），`--require` 都满足。有"未验证项"本身不影响退出码——只要它不是 `--require` 点名的级别。 |
| 1 | 任一级别有 error（包括项目配置的 error）；`--strict` 下有 warn；`--require` 的级别未执行或后端不符。 |
| 2 | 用法错误：`--backend` 给了合法值以外的值，或把 `--quiet` / `--format` 写在了 `verify` 之后。 |
| 3 | 不在项目内；项目加载不了（如 `document.toml` 有 TOML 语法错误）；`--levels` 或 `--require` 的级别名拼错。 |
| 4 | `--docx` 指向的文件存在但不是有效的 `.docx`。 |
| 5 | 内部错误。 |

两点容易踩：

- **默认级别下 `verify --strict` 必然退出 1。** 默认不跑 pdf 级，就必有一条 `PDF/NOT-VERIFIED`
  warn。要配 `--strict`，请带上 pdf 级和后端：`verify --levels source,docx,pdf --backend word
  --strict`。
- **项目配置有 error 时 `verify` 退出 1，不是 3。** `lint`、`build`、`rules explain` 在配置有
  error 时退出 3；`verify` 照样把能跑的级别都跑完，把配置的 error 一并计入结果，退出 1。
- **`--strict` 与 `--require pdf` 各挡各的。** `--require pdf…` 在 pdf 级没验的每一种情形下都
  退出 1（未要求、没有 PDF、渲染失败、未知来源）；`--strict` 靠的是 pdf 级没验时那条
  `PDF/NOT-VERIFIED` warn，效果相同。两者都**不**看"未验证项"里的具体原因——原因只是给人读的。

**`--format json`** 在诊断之外多出六个字段：

```console
> uv run docxmgr -C examples/acceptance-report --format json verify
{
  "schema_version": 1,
  "command": "verify",
  "summary": {
    "error": 0,
    "warn": 1,
    "info": 1
  },
  "diagnostics": [
    {
      "rule_id": "PDF/NOT-VERIFIED",
      "severity": "warn",
      "message": "PDF 级检查未执行",
      "expected": "有渲染后端或显式 --levels pdf",
      "suggestion": null,
      "location": {
        "file": null,
        "line": null,
        "col": null,
        "end_line": null,
        "end_col": null,
        "part": "word/document.xml",
        "xpath": null,
        "page": null
      },
      "context": null,
      "fixable": false,
      "origin": null
    },
    {
      "rule_id": "DOCX/TOC-FIELD",
      "severity": "info",
      "message": "目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）",
      "expected": null,
      "suggestion": "交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF",
      "location": {
        "file": null,
        "line": null,
        "col": null,
        "end_line": null,
        "end_col": null,
        "part": "word/document.xml",
        "xpath": "//w:instrText[contains(., \"TOC\")]",
        "page": null
      },
      "context": null,
      "fixable": false,
      "origin": null
    }
  ],
  "levels_run": [
    "source",
    "docx"
  ],
  "unverified": [
    "pdf 级（未要求）"
  ],
  "backend": null,
  "pages": null,
  "docx": "<项目目录的绝对路径>\\build\\acceptance-report.docx",
  "pdf": "<项目目录的绝对路径>\\build\\acceptance-report.pdf"
}
```

诊断里的 `location` 对应 11.1 的三级坐标：产物级填 `part`（有更细的位置时再带 `xpath`），版面级
填 `page`（页数记录固定是第 1 页），源稿级填 `file` / `line`；三者都空的 `location` 只出现在
没有 `.docx` 可指的 `PDF/NOT-VERIFIED` 上。`levels_run` 是真正执行了的级别，`unverified` 是
未验证项，`backend` / `pages` 是后端与页数（没有就是 `null`），`docx` / `pdf` 是实际验收的文件
（不存在时为 `null`）。三级全跑时是 `"unverified": []`、`"backend": "word"`、`"pages": 11`。
`--format github` 只输出注解：

```console
> uv run docxmgr -C examples/acceptance-report --format github verify --levels source,docx,pdf --backend word
::info::[DOCX/TOC-FIELD] docx:word/document.xml#//w:instrText[contains(., "TOC")] 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）
::info::[PDF/PAGE-COUNT] pdf:page1 PDF 共 11 页（后端 word）
```

**`--quiet`** 压掉"已验证级别："与"未验证项："两段，诊断与摘要照出，退出码不变；
`--require` 的 `错误：` 行走标准错误，压不掉。

**耗时。** 与 `build` 一样，加全局选项 `--debug` 时在最后多打一行"耗时：…"，五段的含义见
第 10 节。区别在于：不带 `--build` 时只有"验收"一段有数（没有构建，前四段都是 0）；带
`--build` 时前四段来自构建、后一段才是三级验收：

```console
> uv run docxmgr --debug -C examples/acceptance-report verify --levels source,docx,pdf
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 11 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，11 页）
耗时：解析 0 · 素材 0 · 生成 0 · 写出 0 · 验收 254.3 ms（共 254.3）
> uv run docxmgr --debug -C examples/acceptance-report verify --build --pdf --levels source,docx,pdf --backend word
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 11 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，11 页）
耗时：解析 18 · 素材 7 · 生成 730.2 · 写出 5530.1 · 验收 146.4 ms（共 6431.7）
> uv run docxmgr --debug -C examples/acceptance-report verify
docx:word/document.xml [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）

摘要：0 error, 1 warn, 1 info
已验证级别：source, docx
耗时：解析 0 · 素材 0 · 生成 0 · 写出 0 · 验收 137.2 ms（共 137.2）
未验证项：
  - pdf 级（未要求）
```

耗时行夹在"已验证级别"与"未验证项"之间，属于提示性行：`--quiet` 压得掉，也不影响退出码。
`--format json` 下没有这一行，改出 `timings_ms` 字段。

## 12. `docxmgr assets`：资源清单 list / check / deps

**用途。** 回答三个问题：Markdown 引用了哪些图片（`list`）、它们在磁盘上是不是本体
（`check`）、要拉哪些才能构建（`deps`）。"文件存在"**不等于**"文件是本体"——Git LFS
没拉下来时磁盘上只有一百多字节的指针文件，它也存在。资源与 LFS 的完整说明见
[assets-and-lfs.md](assets-and-lfs.md)。

三个子命令都**不联网、不 clone、不读仓库凭据**，默认只用本地资源。

### 参数

| 参数 | 适用 | 含义 |
|---|---|---|
| `--markdown-only` | 三个子命令 | 只读 Markdown，不碰磁盘：不检查文件是否存在、是否为 LFS 指针 |
| `--part ID` | 三个子命令 | 只看指定部件；可重复。匹配不到任何部件按用法错误退出 3 |

`--format`（`text` / `json` / `github`）是**全局选项**，放在子命令之前（第 2 节）。
不带子命令只打印用法，退出 3。

### `assets list`：按项目 / 章列出依赖

每个部件一节，逐行列出引用处（`:行号`）、图片路径、asset ID；只给**有问题**的状态加标签
（`[LFS 指针（本体未拉取）]`、`[不存在]`），没进清单的标 `（未登记）`。同一个文件被多处
引用时按引用处逐行列出：

```console
> uv run docxmgr -C examples/acceptance-report assets list
图片依赖（按部件；共 2 个文件，3 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
body/02_method.md
  :42   assets/step_response.png  asset fig-step
  :43   assets/step_response.png  asset fig-step
body/03_results.md
  :19   assets/step_response.png  asset fig-step
```

清单里登记了但没有任何 Markdown 引用的，列在最后。

### `assets check`：依赖预检

跑一遍资产对账（清单 ↔ 磁盘 ↔ Markdown）并输出诊断——与 `lint` 报的是**同一套**规则
（`ASSET/LFS-POINTER`、`ASSET/MISSING`、`ASSET/HASH-MISMATCH`、`ASSET/UNREGISTERED`、
`ASSET/UNUSED`、`ASSET/SVG-FONT-MISSING` 等），不渲染。退出码随诊断：有 error 退出 1。

```console
> uv run docxmgr -C examples/acceptance-report assets check
0 error, 0 warn, 0 info
```

`ASSET/LFS-POINTER` 的消息带四样定位信息——asset ID、路径、预期类别、本体大小——`建议` 里是
只拉**这一个**路径的命令：

```console
body/02_method.md:42 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 0.5 MB（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:3f7a1c9e5b2d…））
```

`ASSET/MISSING` 的建议**按事实分两种**，不是一律叫人拉取：

| 项目 `.gitattributes` | 建议 | 理由 |
|---|---|---|
| 有 `filter=lfs` 规则盖到这个文件 | `git lfs pull --include="<路径>"` | 文件在 LFS 里，没拉下来 |
| 没有 | 补上文件（它不在项目的 .gitattributes LFS 规则里，拉取没有用） | 文件不在多半是漏加了；叫人去拉取是误导 |

`.gitattributes` 里写着 `*.png filter=lfs …`、`not_yet.png` 没拉下来的实跑：

```console
body/03_results.md:27 [error] ASSET/MISSING: 图片文件不存在：assets/not_yet.png（期望：存在 assets/not_yet.png；建议：git lfs pull --include="assets/not_yet.png"）
```

### `assets deps`：资源依赖清单

`--format json` 时输出机器可读的清单：每个图片的 `path` / `asset_id` / `used_by`（文件与行号）/
`state`（`ok` / `pointer` / `missing` / `unknown`）/ `media_type` / `pointer_size` / `license`，
外加 `registered_unused`（登记了没人用）、`need_pull`（待补拉的路径）与 `pull_command`。
`need_pull` 收两类：LFS 指针，以及**缺失但项目 `.gitattributes` 声明它走 LFS** 的文件
（后者的单条 `MISSING` 诊断也建议拉取，两边一致）。`pull_command` 把它们汇总成**一条**命令，
只拉缺的，不拉全库：

```console
> uv run docxmgr --format json -C <带指针图的项目> assets deps
{
  "schema_version": 1,
  "command": "assets",
  "summary": {
    "error": 0,
    "warn": 0,
    "info": 0
  },
  "diagnostics": [],
  "markdown_only": false,
  "partial": false,
  "assets": [
    {
      "path": "assets/not_yet.png",
      "asset_id": null,
      "used_by": [
        {
          "file": "body/03_results.md",
          "line": 27
        }
      ],
      "state": "missing",
      "media_type": null,
      "pointer_size": null,
      "license": null
    },
    {
      "path": "assets/sample.svg",
      "asset_id": "fig-arch",
      "used_by": [
        {
          "file": "body/01_overview.md",
          "line": 5
        }
      ],
      "state": "ok",
      "media_type": "image/svg+xml",
      "pointer_size": null,
      "license": "proprietary"
    },
    {
      "path": "assets/step_response.png",
      "asset_id": "fig-step",
      "used_by": [
        {
          "file": "body/02_method.md",
          "line": 42
        },
        {
          "file": "body/02_method.md",
          "line": 43
        },
        {
          "file": "body/03_results.md",
          "line": 19
        }
      ],
      "state": "pointer",
      "media_type": null,
      "pointer_size": 482130,
      "license": "proprietary"
    }
  ],
  "registered_unused": [],
  "need_pull": [
    "assets/not_yet.png",
    "assets/step_response.png"
  ],
  "pull_command": "git lfs pull --include=\"assets/not_yet.png,assets/step_response.png\""
}
```


默认的文本格式只给结论：

```console
> uv run docxmgr -C <带指针图的项目> assets deps
图片依赖 3 个；清单里没人引用的 0 个
需要补拉 2 个 LFS 对象（只拉这些，不拉全库）：
  git lfs pull --include="assets/not_yet.png,assets/step_response.png"
```


没有待补拉的 LFS 对象时最后一行换成"没有待补拉的 LFS 对象。"`--quiet` 不压掉这些结果行
（它压的是提示）；`--format github` 只对诊断有意义，`list` / `deps` 在它下面退回文本。

### `--markdown-only`：仅看 Markdown

不碰磁盘。新人刚克隆、还没拉 LFS，甚至素材目录都还没同步时，先知道"这个项目要哪些图"：

```console
> uv run docxmgr --format json -C <带指针图的项目> assets deps --markdown-only
{
  "schema_version": 1,
  "command": "assets",
  "summary": {
    "error": 0,
    "warn": 0,
    "info": 0
  },
  "diagnostics": [],
  "markdown_only": true,
  "partial": false,
  "assets": [
    {
      "path": "assets/not_yet.png",
      "asset_id": null,
      "used_by": [
        {
          "file": "body/03_results.md",
          "line": 27
        }
      ],
      "state": "unknown",
      "media_type": null,
      "pointer_size": null,
      "license": null
    },
    {
      "path": "assets/sample.svg",
      "asset_id": "fig-arch",
      "used_by": [
        {
          "file": "body/01_overview.md",
          "line": 5
        }
      ],
      "state": "unknown",
      "media_type": null,
      "pointer_size": null,
      "license": "proprietary"
    },
    {
      "path": "assets/step_response.png",
      "asset_id": "fig-step",
      "used_by": [
        {
          "file": "body/02_method.md",
          "line": 42
        },
        {
          "file": "body/02_method.md",
          "line": 43
        },
        {
          "file": "body/03_results.md",
          "line": 19
        }
      ],
      "state": "unknown",
      "media_type": null,
      "pointer_size": null,
      "license": "proprietary"
    }
  ],
  "registered_unused": [],
  "need_pull": [],
  "pull_command": null
}
```


此时 `assets list` 不加任何状态标签。`assets check --markdown-only` **不产生任何诊断**——它只收集
引用，不做对账，所以连没登记的图也不报；只多打一行提醒：

```console
仅看 Markdown：不检查文件是否存在、是否为 LFS 指针（去掉 --markdown-only 做完整预检）
0 error, 0 warn, 0 info
```

**它不是"通过"。** 拿到 LFS 本体之前请去掉这个选项再预检一次。

### 与 `lint` / `build` 的关系

资产对账有两个入口：`lint`，以及 `build`（`build` 不跑 lint，所以渲染前自己对一遍）。
`verify --build` 两个都跑，同一个项目对象只对账一次，同一张图不会报两条。渲染层遇到拿不到
本体的图只静默跳过，**诊断统一由对账报**；它只报转换时才知道的 `ASSET/CONVERTER-MISSING` /
`CONVERT-FAILED`（`SVG-UNSAFE` / `SVG-EXTERNAL` 读字节即可判，已归对账层——`lint` 和
`assets check` 对不安全的 SVG 不再假绿）。

`build` 遇到指针图或缺失的图报 error、退出 1，并且**不写出产物**（H9）：`build/` 里上一次的
有效产物字节不变，stderr 说"未构建：有 error，产物未写出（上一次的产物保持不动）"。实测：先正常
构建（61657 B，4 张图），把一张图换成 LFS 指针再 `build` → 退出 1，产物仍是 61657 B、4 张图。
确实要一份缺图的版本时加 `--keep-going`（它会写出产物并标明 `unverified`）。

### `--part` 过滤

只看指定的部件（可重复给多个）。按部件 ID 匹配；`cover` / `toc` 这类没有 ID 的部件按角色名匹配。
部件 ID 见 `document.toml` 的 `[[parts]]`。两种给错的说法不一样：

```console
> uv run docxmgr -C examples/acceptance-report assets list --part nope
错误：--part 没有匹配到任何部件（部件 ID 见 document.toml 的 [[parts]]）
> uv run docxmgr -C examples/acceptance-report assets list --part toc
错误：--part toc 是没有 Markdown 源文件的部件，不是图片依赖的来源
```

都退出 3。`toc` 是**有**这个部件的——它只是没有 Markdown 源文件，不是图片依赖的来源。

**只看部分部件时不判"没人用"。** 别的部件没看，"清单里谁没人用"这个问题回答不了；以前会把这个
部件没引用、别的部件正在用的图报成 `ASSET/UNUSED`，用户可能据此把一张正在用的图从清单删掉。现在
`--part` 下不判 UNUSED、`registered_unused` 为空，并明说一句：

```console
> uv run docxmgr -C examples/acceptance-report assets list --part ch-overview
只看了所选部件：没判定哪些资产没人用（去掉 --part 看全项目）
图片依赖（按部件；共 1 个文件，1 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
只看了所选部件：没判定哪些资产没人用（去掉 --part 看全项目）
```

## 13. `docxmgr review`：审阅稿导出与来稿回收

Markdown 是唯一主稿；Word 来稿是**审阅快照**。这一组命令解决的是"别人在 Word 里改了、批了，怎么把改动
可审计地收回 Markdown"——**工具不直接改正文**：读出修订和批注、分开登记、与当前稿三方比较、给出候选补丁与
冲突清单；只有显式批准的候选才落盘，且先备份、后 lint + build、留差异、可回滚。

### 13.1 六个子命令

| 子命令 | 做什么 | 碰不碰源稿 |
|---|---|---|
| `review export` | 登记基线（旧底稿）：绑定源稿每个文件的 sha256、git commit、模板与产物 sha256、页数、**锚点表**（稳定 ID → 书签名）与**段落表**（A） | 不碰；写 `review/bl-<sha12>/baseline.json` |
| `review import <来稿.docx>` | 原件**逐字节**归档到 `review/inbox/in-<sha12>/`（按内容寻址，不覆写），读出修订与批注，关联基线，打印人工核对表 | 不碰 |
| `review compare <in-…>` | 三方比较 A（基线段落表）/ B（来稿）/ C（当前 Markdown）→ 每条改动一个裁决；裁决同时以 `REVIEW/*` 诊断发出 | 不碰；`--out` 写 JSON |
| `review apply <in-…> [--approve N…]` | **不带 `--approve` 是 dry-run**；显式批准的候选才落盘，只改批准条目 | 只有批准时 |
| `review list` | 索引三类记录：基线 / 来稿 / 应用记录，只列不删 | 不碰 |
| `review rollback <applied-id>` | 用应用记录的备份还原源文件；回滚前先备份当前状态，还原后重跑 build | 是（还原） |

所有子命令都要求在项目内运行（否则退出 3）。产物目录 `review/` 由各项目自己的 `.gitignore` 忽略。

### 13.2 锚点与"不猜段"

`review export` 时，每个带稳定 ID 的标题（`{#sec:…}`）在 docx 里都有一个 `_Ref_…` 书签；基线把
**稳定 ID → 书签名** 记下来。来稿里每条改动按"最近的节书签"归到一个稳定 ID。

- 节书签之后的段落都归它，直到下一个节书签；图 / 表 / 公式的书签只管自己所在的段落（它们出现在正文
  中间，若也"延续"，后面的正文全归给最近的图）。
- **来稿对不上任何锚点 → `unresolved`，不静默猜段**（任务书 brief.md:104）：`compare` 只输出待处理说明。
  历史来稿是旧构建器生成的（书签 `_Toc…`），全部走这条路——见 [stage-5/empirical.md](stage-5/empirical.md)。

### 13.3 裁决

| 裁决 | 条件 | 能否 `--approve` |
|---|---|---|
| `candidate` 候选 | A 在 C 里原样存在（归一化后相等：去空白 / NFKC / 小写——Word 往返会改空格与引号，不算改字）→ B 的改动可采纳；patch 带文件 / 行号 / from / to | 能 |
| `conflict` 冲突 | 同一段 C 也改了：在同一锚点下找最像 A 的段落作 C，列出 A / B / C 与相似度；新增段前面的那段两边都动了也判冲突 | 不能 |
| `pending` 待处理 | 没有可靠锚点（单段） | 不能 |
| `format_only` | `rPrChange` / `pPrChange`：可见不采纳（格式由模板与 profile 决定，不从审阅稿回收） | 不能 |
| `comment` | 批注：意见不是替换正文的命令 | 不能 |
| `needs_human` | 移动修订、表格结构类（`cellIns` / `cellMerge` / `tblPrChange`…）、段落合并：证据保留，工具不猜 | 不能 |

同一段里"删旧、插新"识别为**替换**（以段落为单位判：真实来稿里 del 与 ins 多数隔着书签或 run，相邻匹配只能找到 7/39）。
表格单元格里的**文字**修订照常登记（标 `in_table`）——任务书点名的是"表格结构"。

### 13.4 实跑

下面是一个完整流程，内容全是合成的。`<项目>` 是项目目录，`<in-…>` / `bl-<…>` 是内容寻址的 ID。

**① 登记基线。** 源稿 8 个文件各记 sha256 与 commit：

$ docxmgr -C <项目> review export
0 error, 0 warn, 0 info
基线 bl-<…>  → <项目>\review\bl-<…>\baseline.json
  源稿 8 个文件，commit 563d0d7d8d95
  模板 templates/base.docx  sha256 f0efc3728f34…
  审阅稿 sha256 50f70859d1a9…
  锚点 4 个（稳定 ID → 书签名）

**② 归档一份来稿。** 替换 + 插入 + 批注各一处，都归到 `sec:bg`；作者只给代号（`w:initials` 含真名，工具不读）：

$ docxmgr -C <项目> review import <电控批注稿.docx>
0 error, 0 warn, 0 info
来稿 <in-…>  ← 电控批注稿.docx（40,284 B）
  对上基线 bl-<…>（4 个锚点）
  仅批注 1，插入 1，替换 1
  —— 人工核对表（工具不改正文）——
  · sec:bg  替换  删：「旧算法」  加：「新算法」
  · sec:bg  插入  加：「试验环境见附录。」
  · sec:bg  仅批注  现行：「这一段的论据不够。」
  ✎ 批注 950（作者1）@ sec:bg：这句需要补依据。
  归档：<in-…>/original.docx（原件逐字节保留）

**③ 再归档一份**，然后**把当前 Markdown 的第 2 段改掉**（模拟"源稿也在往前走"），再比较——同段冲突 + 来稿对的是旧版本：

$ docxmgr -C <项目> review import <第二份.docx>
0 error, 0 warn, 0 info
来稿 <in-…>  ← 第二份.docx（40,247 B）
  对上基线 bl-<…>（4 个锚点）
  仅批注 1，替换 1
  —— 人工核对表（工具不改正文）——
  · sec:bg  替换  删：「常温」  加：「低温」
  · sec:bg  仅批注  现行：「这一段的论据不够。」
  ✎ 批注 950（作者1）@ sec:bg：重复次数的依据？
  归档：<in-…>/original.docx（原件逐字节保留）

$ docxmgr -C <项目> review compare <in-…>
body/01_overview.md:7 [error] REVIEW/CONFLICT: sec:bg：来稿与当前稿改了同一段且文本不一致（期望：A（基线）：试验在常温下进行，共重复三次。；建议：B（来稿）：试验在低温下进行，共重复三次。；C（当前）：试验在高温下进行，共重复五次。——人工合并）
- [error] REVIEW/COMMENT-NOT-APPLIED: sec:bg：批注未采纳（意见不是命令，由人决定）  ⟪重复次数的依据？⟫
- [error] REVIEW/VERSION-UNKNOWN: 来稿 <in-…> 对的是旧版本：基线 bl-<…> 登记之后源稿已经改过（期望：来稿所对基线的源稿 sha256 与当前源稿一致；建议：逐条裁决仍然有效；没被采纳的改动请对照当前源稿确认没有被别的方式改过）

摘要：3 error, 0 warn, 0 info
来稿 <in-…>  对基线 bl-<…>  三方比较（A 基线 / B 来稿 / C 当前 Markdown）
  ⚠ 这份来稿对的是旧版本：基线登记之后源稿已经改过（review list 里该基线为 stale）。下面逐条的裁决仍然有效，但没被采纳的改动请对照当前源稿确认没有被别的方式改过。
  候选 0，冲突 1，待处理 0，纯格式（不采纳） 0，批注 1，待人工 0
  · [冲突] sec:bg  replace  两边都改了这段（C 与 A 相似度 0.87）：请人工合并，保留谁改了什么。
      A：「试验在常温下进行，共重复三次。」
      B：「试验在低温下进行，共重复三次。」
      C：「试验在高温下进行，共重复五次。」
  · [批注] sec:bg  批注（作者1）：重复次数的依据？
      针对现行文本：「这一段的论据不够。」
  默认 dry-run：这里只给出候选补丁与核对表，不落盘。应用请用 review apply 并逐条批准。

诊断指向 `body/01_overview.md:7`（C 的位置），`expected` / `suggestion` 里带 A / B / C 三个版本。**默认退出 0**：核对表就是产出；
`--strict` 才让 error 级诊断影响退出码。

**④ 第一份来稿**：替换是候选，插入是冲突（它前面那段 B 自己也改了，要一起看——保守判冲突）：

$ docxmgr -C <项目> review compare <in-…>
- [error] REVIEW/COMMENT-NOT-APPLIED: sec:bg：批注未采纳（意见不是命令，由人决定）  ⟪这句需要补依据。⟫
- [error] REVIEW/CONFLICT: sec:bg：来稿新增了一段，但它前面的那段两边都动了（期望：B 新增了一段，但它前面的那段在 C 里已经变了：请人工决定插在哪。）  ⟪试验环境见附录。⟫
- [error] REVIEW/VERSION-UNKNOWN: 来稿 <in-…> 对的是旧版本：基线 bl-<…> 登记之后源稿已经改过（期望：来稿所对基线的源稿 sha256 与当前源稿一致；建议：逐条裁决仍然有效；没被采纳的改动请对照当前源稿确认没有被别的方式改过）

摘要：3 error, 0 warn, 0 info
来稿 <in-…>  对基线 bl-<…>  三方比较（A 基线 / B 来稿 / C 当前 Markdown）
  ⚠ 这份来稿对的是旧版本：基线登记之后源稿已经改过（review list 里该基线为 stale）。下面逐条的裁决仍然有效，但没被采纳的改动请对照当前源稿确认没有被别的方式改过。
  候选 1，冲突 1，待处理 0，纯格式（不采纳） 0，批注 1，待人工 0
  · [候选] sec:bg  replace  → 候选补丁 body/01_overview.md:5
      A=C：「本装置采用旧算法完成计算，结果稳定。」
      B  ：「本装置采用新算法完成计算，结果稳定。」
  · [冲突] sec:bg  insert  B 新增了一段，但它前面的那段在 C 里已经变了：请人工决定插在哪。
      A：「」
      B：「试验环境见附录。」
      C：「」
  · [批注] sec:bg  批注（作者1）：这句需要补依据。
      针对现行文本：「这一段的论据不够。」
  默认 dry-run：这里只给出候选补丁与核对表，不落盘。应用请用 review apply 并逐条批准。

**⑤ `review apply`：不带 `--approve` 是 dry-run**，全部条目带编号（非候选注明不可批准与原因）；批准一条不可批准的 → 整批拒绝、一个文件都不改；批准候选才落盘：

$ docxmgr -C <项目> review apply <in-…>
0 error, 0 warn, 0 info
review apply：dry-run（没有 --approve，不改任何文件）。全部条目如下，编号用于 --approve N（只有「候选」能批准）：
  [1] sec:bg  候选  replace  body/01_overview.md:5
       - 本装置采用旧算法完成计算，结果稳定。
       + 本装置采用新算法完成计算，结果稳定。
  [2] sec:bg  冲突  ✗ 不可批准——B 新增了一段，但它前面的那段在 C 里已经变了：请人工决定插在哪。
  [3] sec:bg  批注  ✗ 不可批准——批注是意见，不是替换正文的命令；由人决定怎么改。

$ docxmgr -C <项目> review apply <in-…> --approve 2
错误：不能应用——#2：是「冲突」，不是候选——只有候选能应用。一个文件都没改。
[退出码 1]

$ docxmgr -C <项目> review apply <in-…> --approve 1
0 error, 0 warn, 0 info
已应用 1 条（批准 1）：改动 body/01_overview.md
  备份与记录：review/applied/（diff 已留）
  lint：0 error；build：退出 0
  -本装置采用旧算法完成计算，结果稳定。
  +本装置采用新算法完成计算，结果稳定。

**⑥ `review list`** 三类分列，`review rollback` 还原并重跑 build：

$ docxmgr -C <项目> review list
0 error, 0 warn, 0 info
基线（旧底稿）1 个：
  bl-<…>  2026-12-20T19:20:35+00:00  commit 563d0d7d8d95  stale  来稿 2 份
来稿（原件）2 份：
  <in-…>  2026-12-20T19:20:35+00:00  anchored  ← 电控批注稿.docx  仅批注 1，插入 1，替换 1
  <in-…>  2026-12-20T19:20:36+00:00  anchored  ← 第二份.docx  仅批注 1，替换 1
应用记录（过程稿）1 条：
  20261220T192037Z-<in-…>  2026-12-20T19:20:38+00:00  批准 1  改动 body/01_overview.md

$ docxmgr -C <项目> review rollback 20261220T192037Z-<in-…>
0 error, 0 warn, 0 info
已回滚 20261220T192037Z-<in-…>：还原 body/01_overview.md；已重跑 build（退出 0）；当前状态备份在 review/applied/20261220T192038Z-rollback-20261220T192037Z-<in-…>/backup

**⑦ `--format json`**：`diagnostics` 与结构化的 `compare`（items 带 A / B / C、裁决、C 的文件 / 行号、`baseline_status`）：

$ docxmgr -C <项目> --format json review compare <in-…>
{
  "schema_version": 1,
  "command": "review",
  "summary": {
    "error": 3,
    "warn": 0,
    "info": 0
  },
  "diagnostics": [
    {
      "rule_id": "REVIEW/CONFLICT",
      "severity": "error",
      "message": "sec:bg：来稿与当前稿改了同一段且文本不一致",
      "expected": "A（基线）：试验在常温下进行，共重复三次。",
      "suggestion": "B（来稿）：试验在低温下进行，共重复三次。；C（当前）：试验在高温下进行，共重复五次。——人工合并",
      "location": {
        "file": "body/01_overview.md",
        "line": 7,
        "col": null,
        "end_line": null,
        "end_col": null,
        "part": null,
        "xpath": null,
        "page": null
      },
      "context": null,
      "fixable": false,
      "origin": null
    },
    {
      "rule_id": "REVIEW/COMMENT-NOT-APPLIED",
      "severity": "error",
      "message": "sec:bg：批注未采纳（意见不是命令，由人决定）",
      "expected": null,
      "suggestion": null,
      "location": null,
      "context": "重复次数的依据？",
      "fixable": false,
      "origin": null
    },
    {
      "rule_id": "REVIEW/VERSION-UNKNOWN",
      "severity": "error",
      "message": "来稿 <in-…> 对的是旧版本：基线 bl-<…> 登记之后源稿已经改过",
      "expected": "来稿所对基线的源稿 sha256 与当前源稿一致",
      "suggestion": "逐条裁决仍然有效；没被采纳的改动请对照当前源稿确认没有被别的方式改过",
      "location": null,
      "context": null,
      "fixable": false,
      "origin": null
    }
  ],
  "compare": {
    "schema_version": 1,
    "status": "compared",
    "baseline_id": "bl-<…>",
    "summary": {
      "candidate": 0,
      "conflict": 1,
      "pending": 0,
      "format_only": 0,
      "comment": 1,
      "needs_human": 0
    },
    "items": [
      {
        "verdict": "conflict",
        "anchor_id": "sec:bg",
        "kind": "replace",
        "A": "试验在常温下进行，共重复三次。",
        "B": "试验在低温下进行，共重复三次。",
        "C": "试验在高温下进行，共重复五次。",
        "file": "body/01_overview.md",
        "line": 7,
        "in_table": false,
        "similarity": 0.867,
        "advice": "两边都改了这段（C 与 A 相似度 0.87）：请人工合并，保留谁改了什么。"
      },
      {
        "verdict": "comment",
        "anchor_id": "sec:bg",
        "comment_id": "950",
        "comment": "重复次数的依据？",
        "author": "作者1",
        "context": "这一段的论据不够。",
        "advice": "批注是意见，不是替换正文的命令；由人决定怎么改。"
      }
    ],
    "note": "默认 dry-run：这里只给出候选补丁与核对表，不落盘。应用请用 review apply 并逐条批准。",
    "incoming_id": "<in-…>",
    "baseline_status": "stale"
  }
}

### 13.5 边界

- **工具做的是可审计提取，不是无损合并。** 冲突、待处理、待人工的条目工具不替人决定。
- 读取器只认 `word/document.xml` + `word/comments.xml` 的标准元素；WPS 私有扩展、脚注 / 尾注 / 文本框里的修订不在覆盖范围。
- 基线 `current` / `stale` 比**源稿**的 sha256，不比产物——产物 docx 嵌了日期，同一份源稿两次 build 的 sha 都不同。
- `apply` 改源稿时保持原有换行（LF 仍是 LF，CRLF 仍是 CRLF）；应用后 lint 或 build 有 error 会从备份还原。
- 旧书签体系（`_Toc…`）到稳定 ID 的映射属适配层，不进核心包。

## 14. 常用组合

**新建 → lint → build → verify。** 四条命令都已可用。下面是在装有 Word 的机器上从零跑一遍的
完整输出（`init` 每次生成的模板 sha256 不同；路径按惯例写成占位）：

```console
> uv run docxmgr init my-report --title "设备验收报告" --id equip-acceptance
已初始化项目 equip-acceptance → <目标目录的绝对路径>（10 个文件；模板 sha256 …）
下一步：docxmgr lint && docxmgr build
> uv run docxmgr -C my-report lint
0 error, 0 warn, 0 info
> uv run docxmgr -C my-report build --pdf
0 error, 0 warn, 0 info
已生成 <项目目录的绝对路径>\build\equip-acceptance.docx 与 PDF（word，5 页）
> uv run docxmgr -C my-report verify --levels source,docx,pdf --backend word --require pdf:word
docx:word/document.xml#//w:instrText[contains(., "TOC")] [info] DOCX/TOC-FIELD: 目录域为占位，Word 打开后按 F9 刷新（PDF 已由后端刷新）（建议：交付 .docx 前在 Word 里 Ctrl+A → F9 并保存；或只交付 PDF）
pdf:page1 [info] PDF/PAGE-COUNT: PDF 共 5 页（后端 word）

摘要：0 error, 0 warn, 2 info
已验证级别：source, docx, pdf（后端 word，5 页）
```

四条都退出 0：`lint` 做源稿检查（有 error 先改稿），`build --pdf` 出
`my-report\build\equip-acceptance.docx` 与同名 PDF，最后一条三级全验并要求 Word 后端——它退出 0
才算这一版可交付（交付 `.docx` 前仍要按 F9，见 11.6；报告里不要有"未验证项"，见 11.3）。
构建、验收、门槛并成一步的写法：

```console
uv run docxmgr -C my-report verify --build --pdf --levels source,docx,pdf --backend word --require pdf:word
```

**改完稿再出一版，或放进 CI。** `--strict` 让 warn 也挡住流程：

```console
uv run docxmgr -C my-report lint --strict
uv run docxmgr -C my-report build --pdf --strict
uv run docxmgr -C my-report verify --levels source,docx,pdf --backend word --strict
```

`verify --strict` 必须带上 pdf 级和后端：默认级别下必有一条 `PDF/NOT-VERIFIED` warn，`--strict`
一定退出 1（11.7）。CI 机器上没有 Word / LibreOffice 时只验前两级，并显式声明"pdf 级不验"：

```console
uv run docxmgr -C my-report verify --require source --require docx
```

退出 0，pdf 级列在未验证项里，不挡流程。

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
  来源层　：profile:<builtin:en-technical-report.toml>:202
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

## 15. 已知限制（2026-12-20 对账）

与 ADR 对照时尚未落地、或行为容易误解的地方；上文对应位置都有说明，这里集中列出：

- **`build` 失败不等于产物没写。** 渲染有 error 时 DOCX 照样替换旧文件；`--pdf` 失败时旧 PDF
  不删。一律以退出码为准（第 10 节）。
- **环境缺失不都是退出码 4。** 缺公式后端（`MATH/NO-BACKEND`）、缺 SVG 转换器
  （`ASSET/CONVERTER-MISSING`）、`--pdf` 没有渲染后端，目前分别是 error 级诊断与"PDF 未生成"，
  退出 1；只有文件不存在或打不开才是 4。`verify --build --pdf` 没有 PDF 后端时更宽（退出 0，
  见下）。
- **`lint` 的两个小地方。** `--fix` 真修后报告的是**剩余**诊断，不是修前的清单（第 9 节）；
  `TEXT/NUMBER-GROUPING` 的"标准号不报"只对紧跟在字母或符号后面的数字成立，写成
  `GB/T 12345` 这种带空格的标准号仍会被报，需要时在项目里把这条规则降级或关掉。
- **交付 `.docx` 前要刷新目录。** `.docx` 里的目录是有意保留的占位域（11.6）：交付前在 Word 里
  Ctrl+A → F9 并保存；只交付 PDF 则不需要（Word 后端导出时已刷新）。LibreOffice 后端导出的
  PDF 里目录**也是**占位，只能当版式预览。
- **`verify` 的缺陷与边界**（11.3、11.4 有上下文）。头一条关乎"报告可信"，用 `verify` 当
  交付门槛前先看：
  1. **`--build --pdf` 没有 PDF 后端时退出 0**（`build --pdf` 是 1）：pdf 级进未验证项、带一条
     `PDF/NOT-VERIFIED` warn，仅此而已；要挡住流程得加 `--require pdf` 或 `--strict`。
  2. `--build --pdf` 不把 pdf 级加进 `--levels`，与 `--pdf` 的帮助文字不符。
  3. `--build` 没有配置闸门：项目配置有 error 时照样重建并覆盖 `build/` 里的 DOCX
     （`build` 默认拒绝）。
  4. `--require` 的级别名在检查全部跑完之后才校验（`--levels` 是立即退出）。
  5. `DOCX/TOC-FIELD` 的提示"PDF 已由后端刷新"只对 Word 后端成立；LibreOffice 后端、甚至
     没出 PDF 时也这么写。
  6. 规则登记与实现不一致：`DOCX/SECTION-NUMBERING` 标 active 但没有代码触发；
     `PDF/TABLE-SPLIT` 实际在 docx 级检查（看 DOCX 里首行有没有设"重复表头"），不在 pdf 级；
     `PDF/ORPHAN-HEADING` 在两份内置 profile 下永不触发（标题清单取自角色的 `label`，而角色
     没有这个键）。
  7. 版面级实际有效的只有页数记录、空白页、字体回退三项，`PDF/CAPTION-SEPARATED`、
      `PDF/EQUATION-SPLIT`、`PDF/OUT-OF-MARGIN`、`PDF/FONT-NOT-EMBEDDED` 仍是 planned；字体
      回退的期望集合除 profile 外还写死了 12 种常见字体（宋体、黑体、楷体、等线、微软雅黑、
      Times New Roman、Calibri、Calibri Light、Cambria Math、SimSun、SimHei、KaiTi），回退到
      这些字体不会报。
  8. 产物级的逐段规则只看正文顶层段落与表格（页眉页脚、表格单元格内的段落、嵌套表格不在
      内）；并且靠写死的样式 ID（`BodyText`、`FigureCaption`…，即内置基准模板样式名去掉空格）
      识别段落，而不是按 profile `[styles]` 的映射——换了样式名的自定义模板上这部分检查会
      静默跳过（据代码，未实跑）。
  9. 位置坐标的精度不一：段落、表格、目录域精确到 xpath；公式数、SVG 对账、页码域、纸张、
      外部关系这类文档级检查只给到部件（`docx:word/document.xml`）；字体回退固定报第 1 页
      （`pdf:page1`），即使回退的字体出现在别的页。
  10. 耗时行括号里的"共"是五段相加，不是墙钟时间；加载项目、解释器启动等开销不在任何一段里
      （第 10 节"耗时"）。
- **ADR 里规划、只落地一部分的：** ADR 005 的构建元数据——`build --pdf` 现在写
  `build/<id>.build.json`，但只记后端、页数、两个产物的 sha256 与五段耗时（`timings_ms`），ADR
  列的工具 / Python / 平台版本、模板 sha256、profile 版本、源码 git 状态都还没有；各阶段计时
  已有（`--debug`），只是没有独立的 `--timings` 选项；ADR 003 的 pandoc 公式兜底还没接入
  （公式只走 Office 的 `MML2OMML.XSL`）。

## 16. 阶段 6 新增（2026-12-21，试点暴露的缺口）

本节的转录全部来自下面的实跑（`.scratch/gen_cli16.py`），不是手写的。

### 16.1 `path_base = "assets"`：图片路径相对资源目录

图集中放在一个目录、Markdown 里写相对它的路径——真实项目最自然的约定。以前只有 `file`（相对 .md）/ `root`（相对项目根），
清单的 `assets.root` 在路径解析里没人读。现在多一个取值 `assets`：路径相对 `assets.root`。

```toml
[assets]
manifest = "assets.toml"
root = "Materials/图片"
path_base = "assets"      # file = 相对 .md；root = 相对项目根；assets = 相对 root
```

两个调用点（对账层 / 渲染层）共用一个解析函数；写错取值是 `CFG/SCHEMA`（退出 3），不静默当 `file`。

实跑（样例项目，图搬到 `img/sub/pic.svg`，正文写 `![](sub/pic.svg)`）：

```text
$ docxmgr -C demo build
已生成 %TEMP%\AppData\Local\Temp\cli16-ldv2ldfk\build\path-base.docx
→ 退出码 0；DOCX 里 media 2 个
```

### 16.2 页眉占位 `{{part}}` / `{{chapter}}`

模板规格 `[header]` 的文字里可以写占位，渲染时按节替换；页眉页脚按 Word 的链接语义处理——各节默认共享母版的，
替换结果和上一节不同时才断链（页脚的页码域因此保留）。

| 占位 | 替换成 |
|---|---|
| `{{part}}` | 部件标题；没有就用文档标题。**不再退到部件 id**（以前 5 章的页眉全是目录那节的 `toc`） |
| `{{chapter}}` | 该部件第一个一级标题的文字（每章一个节即可） |
| `{{page}}` | PAGE 域（页脚用） |

不用 STYLEREF 域：域代码里的样式名要和 Word 运行时的本地化名一致（中文 Word 是“标题 1”），中英文 Word 不通用——实测三种写法全报错。

### 16.3 封面字段带标签、值可为列表

比赛封面是“作品名称：… / 参赛队员：…（两行）”这种固定字段。profile `[cover]` 里给字段加 `label`，字段值放项目清单 `[meta]`：

```toml
# profile.toml（私有：extends 内置 profile，只覆盖 [cover]）
[cover]
title_key = "contest"

[[cover.fields]]
key = "work"
style = "cover.field"
label = "作品名称"

[[cover.fields]]
key = "author"
style = "cover.field"
label = "参赛队员"
```

```toml
# document.toml
[meta]
contest = "第十二届全国大学生机械创新设计大赛数字孪生设计挑战赛"
work = "数智虾夷扇贝自动化初加工一体机"
author = ["成员甲、成员乙、成员丙", "成员丁、成员戊、成员己"]   # 列表 → 每项一段，后续行对齐不重复标签
```

`label_sep` 默认 `：`。`[meta]` 的值允许字符串列表（dict 仍不允许）。

### 16.4 `-C` 下的相对路径

命令行里的相对路径统一按 `-C` 的目录解析（没给 `-C` 就是当前目录）；绝对路径原样。
以前 `verify --docx`、`build -o`、`template build` 的 `spec` / `-o` 按当前目录解析，和 `lint` / `build` 的源稿不是一个基准。

实跑（从仓库根调用，`-C` 指到项目，`--docx` 写相对路径）：

```text
$ docxmgr -C demo verify --docx build/<id>.docx --levels docx
未验证项：
  - source 级（未要求）
  - pdf 级（未要求）
→ 退出码 0
```

（以前报“不存在”，只能传绝对路径。）

### 16.5 `--pdf` 没出 PDF 时：`BUILD/PDF-FAILED` 带原因

渲染后端没出 PDF 时报一条 `BUILD/PDF-FAILED`（error），消息带后端给的原因；缺可选依赖时直接说装哪个：

```text
BUILD/PDF-FAILED: 要求了 --pdf 但 PDF 未生成：PDF 渲染（无可用渲染后端。word: 缺少可选依赖 win32com：安装 docx-manager[word]（pywin32，仅 Windows））
```

DOCX 仍写出（PDF 失败不连累 DOCX）。可选依赖：`docx-manager[svg]`（resvg-py）、`[pdf]`（pypdfium2）、`[word]`（pywin32，仅 Windows）；仓库开发环境对应 `uv sync --extra svg|pdf|word`。

