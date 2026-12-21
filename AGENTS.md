# AGENTS.md — docx-manager 代理操作手册（抗上下文压缩的持久记忆）

> 任何代理（含被压缩上下文后的自己）开工前**先读本文件，再读 `docs/work-log.md` 最新一节**，再用 `timeline_read` 看任务树。
> 读完再动手；不要凭记忆猜状态。

## 新稿入口（Quarto 论文写作库）

涉及论文写作、迁移或排版时，先读 [edit.md](edit.md)，使用仓库 [quarto-paper](.agents/skills/quarto-paper/SKILL.md) 和其中的源稿与样张。新稿用 Quarto / Pandoc Markdown，按格式、写作、语言三类模板维护。禁止将下文旧版 docxmgr 的自定义语法混进新稿。真实 example 仅留在被忽略的 private 下，禁止上传。旧工具保留作回归对照。

## 1. 项目一句话

**docx-manager**：独立安装、可复用的 Python 包（import 名与 CLI 名均为 `docxmgr`）。
Markdown 是唯一正文主稿；DOCX/PDF 是构建产物与审阅快照。
解决多人 + AI 协作写技术报告时的合并、样式漂移、图表溯源、Word 来稿回收问题。

完整任务书见 `docs/brief.md`（用户原文，只读，不要改）。

## 2. 硬约束（违反任何一条都算失败）

| # | 约束 | 说明 |
|---|------|------|
| H1 | **只写 `D:\code\docx-manager`** | 可以读工作区外的任何文件，可以在工作区内装工具/建 venv；**绝不**写工作区外（含 DigitalTwin、用户全局配置、全局 pip）。临时文件也只能放工作区 `.scratch/`（已 gitignore）。 |
| H2 | **DigitalTwin 只读** | `D:/code/DigitalTwin` 仅作参考。不运行其会原地改文件的脚本；`tools/report/build/report_source.py` 有未提交本地改动，绝不覆盖。 |
| H3 | **远端 = `lscatfish/docx-manager`；可见性归用户，当前为 PRIVATE；计划一律开成 issue、通过 issue 管理** | 经过：我建成 private → 用户 17:5x 改为公开并要求用 issue 管理 → 用户随后**又改回 private**（2026-12-21 19:3x 两种方法核实：匿名访问 403）。**代理不得自行改可见性**。再公开之前先办 #23（缺 LICENSE）并确认 Q38（旧提交回收）。**git 历史不改写**——唯一例外已用掉：用户 2026-12-21 明示"消除需要强制推送"，为清除个人信息做过一次带 lease 的强推（129 个提交的作者 / 提交者改为 noreply，603 个 blob 逐个核对），已完成；**之后不得再强推**。每次开工：`gh issue list` 认领 → 在 issue 下评论进展 → 完成 PR 合入后关闭；issue 与评论用中文；**issue 正文里不得写被覆盖的旧提交哈希**（#17 初版犯过，那等于公开通往旧数据的地址）。 |
| H18 | **提交身份用 GitHub noreply 地址，不得再出现个人信息**（用户 2026-12-21："git 历史里面不能有个人信息"） | 本仓库内提交一律 `git -c user.name=lscatfish -c user.email=196588320+lscatfish@users.noreply.github.com commit …`（本机全局配置仍是旧邮箱，H4 不许改全局；可在这一个仓库里 `git config user.name/user.email` 设本地值）。文档、测试、转录里**不得写入**真实邮箱、本机用户目录（`C:\Users\<名>`）、实名；实跑转录里的临时路径写成 `%TEMP%`。`tests/test_fixtures_meta.py` 的守门范围含这些模式。 |
| H4 | **不装全局依赖、不迁历史** | 全部依赖走 uv 项目环境（`.venv`）。不 `uv tool install`、不 `pip install --user`。 |
| H5 | **私有内容不入通用包** | 比赛附件、队伍资料、私有图像路径、SVG 白名单、报告正文、数据、字体文件、旧稿、官方模板 .docx —— 一律不复制进 `src/`、`tests/`、`examples/`。通用包只含合成内容。 |
| H6 | **核心包不认识具体项目** | 不 import DigitalTwin、不硬编码 Materials/比赛/个人/固定章节/图号/Windows/Office/私有 LFS 地址。一切经项目清单与 profile 配置。 |
| H7 | **不自动执行文档/模板随附代码**；构建默认只用本地资源，不联网、不 clone、不把凭据交给模型。 | |
| H8 | **lint 默认只报告不改字**；`--fix` 只做确定性修订且先给 diff。 | |
| H9 | **错误时不覆盖上一次有效产物**（原子写入）。 | |
| H10 | **不向用户提问**：用户已离开，全部自主决策；拿不准的写进 `docs/open-questions.md` 留档，选最保守方案继续。 | |
| H11 | **Timeline 任务树内容用简体中文**；代码、标识符、commit 用英文/中文皆可但 commit message 用中文。 | |
| H12 | **留档优先**：上下文随时可能被压缩。任何决策、发现、进度，立即写进 `docs/work-log.md` 或 `docs/decisions/`，不要只留在对话里。 | |
| H13 | **子代理并发 ≤ 3**（用户 2026-12-20 指示）。派出前用 `list_agents` 看运行数；满 3 个就自己干活或收尾，等有结果回来再派。首批 6 个属用户明示"不用管"的例外。 | |
| H14 | **禁止降采样**（用户 2026-12-21 04:10 明示"禁止降采样！！！"）：任何图片——源图、产物 DOCX 里的图、来稿里的图——都**不缩放、不重编码、不压缩、不转格式**，嵌入时原字节照搬。背景：实测 DigitalTwin v113 的 37.79 MB 里 37.56 MB 是图，>1200 dpi 的 11 张占 11.8 MB；我曾提议构建时按显示尺寸降到 ≤300 dpi（实验省 30%），用户否决。版本占用空间的抑制只能走**不碰图、不碰稿**的路线（去重、去冗余副本、外链 / LFS 指针、归档旧版），且任何一条都要先问过用户。lint 可以**报告**有效 dpi 过高（只读、不改），让人自己决定。 | |
| H15 | **库与 example 分开，库可独立迁移**（用户 2026-12-21 04:26）：`src/docxmgr` 只含通用能力与包数据（内置 profile / 骨架 / 模板规格），wheel 只含 `docxmgr/`；`examples/`、`docs/`、`tests/`、`private/` 一律不进 wheel。库代码与提示文本**不得假设仓库布局**（不写 `uv sync --extra`、不写 `templates/base.toml` 这种样例文件名——从清单读）。实证机械化：`tests/test_migratability.py`（全新 venv 只装 wheel → init/lint/build）、`tests/test_wheel_contents.py`。版本占用：git 管理后历史版本按需合成、tag 标版本，**工具不加任何去重 / 归档 / 外链逻辑**（Q28 已自决）。 | |
| H16 | **阶段 7 范围 = "对账里不存在的全部支持"**（用户 2026-12-21 13:27）：局部格式（`[文字]{…}` 可嵌套、段落 / 标题属性）——**这一块已暂停，见 issue #18：用户指出它破坏 Markdown 可读性，方向待定，我提的替代方案已被否决**；属性语法的代码处置见 #21——其余：表内放图 / 合并单元格 / 表内套表、扩展接口、验收不依赖内置样式名、文档对拉仓库的人好用、Python 版本下限、CI、未实现的规则、已知缺陷——逐项做完。语法与接口的取舍见 ADR 009 / 010 / 011。拿不准的仍按 H10 选保守方案并记 `open-questions.md`。仓库可见性只能由用户改（H3，Q31）。 | |
| H17 | **分发方式 = 拉仓库 + `uv sync`，不做 Python 包发布**（用户 2026-12-21 14:1x："不用搞那个 package 的东西，那个不好，就保持现在这个样子，别人拉下来直接 uv sync 就完成了"） | 不发 PyPI、不写发布工作流。**许可证未定**（现为 Proprietary，没有 LICENSE 文件；仓库再公开之前必须先定，见 issue #23）。文档、样例、扩展的使用说明都按"仓库就在手边"来写；用户文档不必塞进 wheel。`uv build` 与"wheel 只含 `docxmgr/`"（H15）照旧保留，不受影响。 | |

## 3. 目录约定

```
D:\code\docx-manager
├─ AGENTS.md                 ← 本文件
├─ docs/
│  ├─ brief.md               ← 用户任务书原文（只读）
│  ├─ work-log.md            ← 工作日志：按时间倒序，每节含"做了什么/证据/下一步"
│  ├─ open-questions.md      ← 拿不准的问题与保守选择
│  ├─ decisions/             ← ADR：每个决策一个文件（NNN-标题.md）
│  ├─ stage-0/               ← 阶段 0 勘察产出（证据表、规则登记草表等）
│  ├─ markdown-spec.md       ← 受限 Markdown 规格（人机共用，唯一定义处）
│  ├─ authoring-guide.md     ← 一页写作指南
│  ├─ error-codes.md         ← 错误编号表
│  ├─ rule-registry.md       ← 规范登记表（国标/模板/偏好/兼容）
│  └─ assets-and-lfs.md      ← 资源清单与 LFS 方案
├─ src/docxmgr/              ← 通用核心包
├─ profiles/                 ← 可版本化的规范包（声明式配置，无代码）
├─ templates/                ← 合成排版基准模板（.docx）+ 来源/版本登记
├─ examples/                 ← 两套合成样例：A 设备验收报告；B 另一种结构
├─ tests/                    ← pytest（fixtures 金样/反样）
├─ .scratch/                 ← 临时文件（gitignore）
└─ .venv/                    ← uv 管理
```

## 4. 工作流程（每个工作回合）

1. 读 `AGENTS.md` → `docs/work-log.md` 顶部 → `timeline_read(status=unfinished)`。
2. 认领一个叶子任务（`timeline_tasks` 设 `active`），只做这一件事。
3. 做完：`uv run pytest -q` 必须绿；`uv run ruff check .` 必须干净。
4. 写 work-log（证据、文件路径、数字），更新 timeline（`done` + note），`git commit`（中文 message，说明"为什么"）。
5. 阶段全部 done 后写阶段总结到 `docs/stage-N/README.md`，打 tag `stage-N`。
6. 再 `timeline_pull` 取下一个。**不跳阶段**：阶段 N 的过关证据齐了才开 N+1。

### 派发子代理时

- 一律 `subagent`（独立上下文），prompt 必须自带：硬约束摘要（H1/H2/H5）、要读的绝对路径、要写的绝对路径、输出格式、语言（中文）。
- **同时运行 ≤ 3 个**（H13）。
- 子代理只读 DigitalTwin、只写指定文件；要求"证据带路径:行号"。
- 拿回结果后**自己抽查**关键证据（打开它引用的文件行核对）再采信。
  勘察类产出统一放 `docs/stage-0/survey-*.md`，文件头带"仅本地留档，公开发布前需脱敏"提示。

## 5. 关键设计决策（详见 `docs/decisions/`）

| 决策 | 选择 | 理由摘要 |
|------|------|----------|
| Python / 管理 | 开发用 Python 3.14 + uv 0.12（`.python-version`）；包要求 **>= 3.11**（ruff `target-version = "py311"`，CI 矩阵 ubuntu × 3.11 / 3.14 + windows × 3.14） | 用户指定 3.14 为开发版本；下限 3.11 是逐版本实测的最低可用版本，再低没有 `enum.StrEnum` / `tomllib`（Q01） |
| 发行名 / import / CLI | `docx-manager` / `docxmgr` / `docxmgr` | 短、无歧义 |
| 三层 | 通用包 `src/docxmgr`；profile `profiles/*.toml`（声明式）；项目实例 `document.toml` + Markdown | 见 docs/decisions/001 |
| Markdown 方言 | CommonMark + 受限扩展（表格、front matter、数学、属性），AST 检查，正则只查词法 | 待阶段 0 勘察后定 |
| 配置格式 | TOML（stdlib `tomllib` 读；schema 用随包 JSON Schema 版本化） | 无 YAML 缩进坑 |
| 渲染后端 | Word COM（Windows，可选）/ LibreOffice headless（可选，标注） | 缺后端时明确告知未验 |
| 排版基准模板 | **声明式 `template.toml` → `docxmgr template build` 生成样式完备 .docx**；参考文档用 `docxmgr template measure` 测量后定稿规格（ADR 004，2026-12-20 修订） | 官方附件 2 是 95% 直接格式、无 Caption/TOC 样式，不能当母版 |
| 公式 | latex2mathml → MathML → Office `MML2OMML.XSL`（首选）/ pandoc 批量（兜底）；无后端即构建失败（ADR 003） | 真实语料 223/223 验证通过 |
| 原生 SVG | python-docx 直接写 `asvg:svgBlip` + PNG 后备，不需要 COM；转换器 resvg-py（可选 extra） | 已验证 Word 渲染为矢量 |
| 诊断/退出码 | `AREA/NAME` 规则 ID；级别 error/warn/info；退出码 0/1/2/3/4/5（ADR 006） | |
| 阶段 0 结论 | 见 `docs/stage-0/README.md`（TL;DR、证据表 E01–E28、流程、痛点） | tag `stage-0` |

## 6. 常用命令

```powershell
uv sync                                   # 建环境（Python 3.14）
uv run docxmgr --help
uv run pytest -q
uv run ruff check .
uv build                                  # 出 wheel
```

Shell 是 PowerShell；长输出用 `| Out-File` 存到 `.scratch/` 再 `read`。
读文件用 `read` 工具，不用 `cat`。搜内容用 `grep` 工具。

### 测量与转录的坑（2026-12-21 阶段 4 一天摔了六次，全部实测）

**测量工具本身会撒谎。拿它去改代码之前先确认它量的是真的。**

- **退出码不能在管道后面取**：`uv run docxmgr … | Select-Object -First 1` 之后的 `$LASTEXITCODE`
  是管道提前终止后的值（曾显示 `assets` 在项目外退出 0，实际是 3）。用 `subprocess.run(...).returncode`。
- **`python -I` 会忽略 `PYTHONIOENCODING`**：子进程 stdout 变 GBK，中文输出成乱码——曾把 4 行乱码写进
  `cli.md`。要读中文输出就**不要加 `-I`**，并在写盘前断言 `"\ufffd" not in out`。
- **读 pytest 的计数 / 选中项**：不要在 PowerShell 管道里拼（`Select-Object -Last 1` 取到空行、`2>&1`
  后的 `Where-Object` 吃掉对象流）。用 Python `subprocess` 取原始文本再 `re.search(r"(\d+)/(\d+) tests? collected")`。
- **反向验证每项必须独立**：改 → 测 → **字节还原并校验**。多步之间不还原，后面的"通过"是带着前面的缺陷跑出来的。
  锚点带足上下文保证唯一（`assert s.count(old) == 1`），缩进数错就匹配不上。
- **空结果不算通过**：反向验证后 pytest 没有正常结束（输出里既无 passed 也无 failed）= 没验证。
- **断言先问"它失败得了吗"**：两样例的 `sample.svg` 内容完全相同，"各自嵌的是自己的图"这句话没有检验力。
- **文档里的转录只能来自实跑**：手写的 oid / 大小 / 文件名会被实跑对照抓住。生成转录用 Python 脚本 +
  `subprocess`，不要在 PowerShell 里内联含引号的内容（单引号会当字符串边界，`\"` 会原样写进文件）。
- **`apply_patch` 改只差缩进的相似行时，hunk 要把整个块连缩进一起带上**（2026-12-21 02:xx 连摔两次）：
  给 `w_src` 加个空格，hunk 的上下文只带了一行，结果把 `w_src = " 清单的 width_mm"` 从 `if` 块里挪到了外面
  ——归因永远说"清单"，228 条测试全绿放行（那条断言写成 `A in x or B in x`，永远为真）；另一处把
  字典字面量里一行的缩进从 20 格改成 4 格，语法不受影响所以没人报。**改完 `git diff` 逐行看缩进**；
  相似行相隔不到 5 行时改用 `edit` 整段字面替换。
- **子代理交回的文件要立刻读"风险 / 开放问题"那一节，不能只看摘要**：ADR 008 在 00:35 前就写好了，
  开放问题里的 O1–O3 是三条假绿（`path_base="root"` 时 lint / build 退出 0 而 DOCX 里一张图都没有），
  我却整整一轮没读到。子代理报的缺陷先自己复现——这次全部属实，但其中一条的"当前行为"已因别的
  修复而变，复现让修法更准。
- **Python 3.14 允许无括号的异常元组**（`except A, B:`；ruff UP041 会去掉括号）。看着像语法错误，
  其实合法、能导入——别凭印象判，`compile()` 一下。
- **不要用 `git checkout <提交>` 做"逐提交核查"，更不要在循环里 checkout / stash**（2026-12-21 01:52
  险情）：循环里 `git checkout $c` 之后回退那行引用了不存在的分支名，HEAD 停在了 17 个提交之前，
  子代理正好在用旧代码转录。恢复靠 `git branch --points-at <最新提交>` 找到 `main` 再 `git checkout main`
  ——工作区的未提交修改因为在两个提交间无差异被原样带过去，一字未丢。**要看旧提交用
  `git show <提交>:<路径>`，要跑旧代码用 `git worktree add .scratch/wt <提交>`**，主工作区的 HEAD
  在有子代理运行时绝不离开分支。每次操作后 `git rev-parse --short HEAD` + `git branch --show-current`
  核对，detached 就是不对。
- **`git add` 报 "The following paths are ignored" 就是在告诉你提交是残缺的——停下来看**（2026-12-21 02:30）：
  我加的仓库级 `**/review/` 本意是忽略项目产物目录，却把源码目录 `src/docxmgr/review/` 也忽略了；
  `git add` 明明报了，我没当回事，提交里只有测试没有读取器。本地测试能过是因为文件在磁盘上，
  干净检出会全红。规则：① 仓库级 `.gitignore` 不写可能与源码目录同名的规则（产物目录由各项目
  自己的 `.gitignore` 管）；② `git add` 后看 `git status --short`，该出现的 `A` 没出现就是被忽略；
  ③ 大改动提交后用一次性 worktree 从 HEAD 干净检出跑一遍测试
  （`git worktree add .scratch/wt HEAD` → `PYTHONPATH=wt/src pytest` → `worktree remove`）。
- **有缓存的代码，反向验证撤之前先清缓存**（2026-12-21 04:5x）：撤掉 SVG 尺寸归一化后测试仍绿——PNG 后备
  按 svg 的 sha 缓存在 `%TEMP%/docxmgr-svg-cache/`，上一次转好的直接命中，根本没走 resvg。清缓存后才变红。
  顺带抓出真 bug：缓存键不含 dpi，改了 `raster_min_dpi` 旧缓存不失效（已修）。同类：模板 / 产物 / 基线的
  内容寻址缓存都要看键里有没有包含所有影响结果的参数。
- **bytes 模式的 `re` group 是 bytes**：`group(2) == "%"` 永远 False、`dict.get(b"mm")` 查不到、`in ("", "px")`
  永远不命中——不报错，静默走错分支。对 bytes 正则的 group 先 `.decode()` 再比较 / 查表。
- **在生成代码的脚本里写正则会丢转义**（一天三次）：Python 字符串里的 `\b`、`\s` 到了目标文件变成退格 /
  字面 s。写含正则的源码用 `write` / `edit` 工具直接落盘，不要套一层 `.scratch/*.py` 再 `write_text`。
