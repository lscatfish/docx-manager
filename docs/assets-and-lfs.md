# 资源清单与 Git LFS 方案

> 状态：**已实现行为 + 使用说明**（阶段 4，代码 `30c1093`）。`docxmgr assets list / check / deps`、LFS 指针检测、
> 缺资产诊断与最小补拉建议、离线复建、SVG 嵌入策略均已实现；仍成立的限制与开放问题集中在
> [第 10 节](#10-已知限制与开放问题)。
> 本文每段转录都来自实跑（`docx-manager 0.1.0`，2026-12-21；`git 2.55.0`、`git-lfs 3.7.1`），转录上方的 HTML 注释
> 记着产出它的命令、结果编号与代码指纹。代码再改动时整批重跑即可刷新（10.3）。
> 关联：任务书 §5（`docs/brief.md:80-86`）；`docs/stage-0/survey-assets.md`（旧实现现状勘察）；
> [ADR 008](decisions/008-资源清单与LFS.md)（"为什么这么定"）；命令细节见 [cli.md 第 12 节](cli.md)。

## 1. 勘察结论（为什么是从零建立）

旧实现的 `.gitignore` 把素材目录整体忽略，并全局忽略 png / svg / jpg / jpeg（`docs/stage-0/survey-assets.md`）；
被查的 1118 个文件 **0 个 LFS 指针**。图片与交付件既不在 Git 也不在 LFS——全靠本地目录。
阶段 4 的 LFS 方案是**建立**，不是迁移；不改老仓库。

## 2. 原则

| 原则 | 含义 | 落在哪 |
|---|---|---|
| 按需入库 | 哪些二进制走 LFS 由**项目自己的 `.gitattributes`** 声明；不默认给所有 zip/docx/输出开 LFS | 第 8 节；`docxmgr init` 骨架的 LFS 行全部注释 |
| 文本默认普通 Git | Markdown、TOML、脚本、小型 CSV、可直接审阅的文本 SVG 走普通 Git；很大或机器生成的 SVG 可由项目显式入 LFS（"扩展名是 svg 就一定不用 LFS"不成立） | 第 8 节 |
| 稳定 asset ID | 资源清单里每个素材一个 ID；路径可变、ID 不变；正文引用 ID 或相对路径，工具解析到文件 | 第 3 节 |
| 来源可追 | 每条记录源路径/格式、用途、许可或私有范围；必要时记录源数据版本、生成命令、转换参数、校验值、替代资产 | 第 3 节 |
| 渲染不改源 | 输出图、临时 PNG、缩略图、成品一律在缓存/构建目录；**不提交每次 build 结果** | SVG→PNG 后备写系统临时目录，不回写素材目录 |
| 缺失即报错 | LFS 指针未拉取 → 报 asset ID、路径、预期类别、最小补拉命令；**不塞占位图**、不以"文件存在"放行 | 第 4 节（`ASSET/LFS-POINTER`、`ASSET/MISSING`） |
| 本地优先 | 默认构建只用本地；不自动 clone、不拉全库、不把凭据交给模型 | 第 5、6 节：工具只**打印** `git lfs pull` 命令，从不执行 |

## 3. 资源清单 `assets.toml`

每个二进制素材一条 `[[assets]]`，一个稳定 ID；路径可变、ID 不变。`docxmgr init` 会写入带注释的骨架
（`src/docxmgr/data/scaffold/zh/assets.toml:1-17`），结构定义在 `src/docxmgr/config/datafiles.py:13-38`。

```toml
schema_version = 1

[[assets]]
id = "fig-arch"                  # 稳定 ID；诊断里的 "asset fig-arch" 指的就是它
path = "assets/architecture.svg" # 相对项目根
media_type = "image/svg+xml"     # 可选；不给则按扩展名推断，再与文件内容（魔数）核对
sha256 = "<64 位十六进制>"        # 可选；给出则校验（ASSET/HASH-MISMATCH）
embed = "native"                 # native | png | auto：怎么嵌这张 SVG（见下表）
fallback = "fig-arch-png"        # PNG 后备：填 asset ID（不是路径），必须是清单里已有的条目
license = "proprietary"          # SPDX 标识 | proprietary | unknown；缺 → ASSET/NO-LICENSE
source = "self-drawn"            # self-drawn / teammate-draft / software-screenshot / site-photo / vendor-material / publication / statistics / generated
privacy = "internal"             # public / internal / private
derived_from = "fig-arch-src"    # 可选：由哪个资产生成；同样必须是已有的 ID
transform = "rasterize(scale=4)" # 派生参数（自由文本）
```

（被 `fallback`、`derived_from` 引用的两条 `fig-arch-png`、`fig-arch-src` 此处省略。）

**哪些字段现在真的起作用**（2026-12-21 实跑核对，代码 `30c1093`；行号以该提交为准）：

| 字段 | 现状 | 依据 |
|---|---|---|
| `id`、`path` | **生效**：按路径对上 Markdown 的图片引用；ID 出现在诊断与 `deps` 清单里 | 第 5 节各转录 |
| `media_type` | **生效**：`LFS-POINTER` 的"预期 …"；与内容不符报 `ASSET/MEDIA-TYPE-MISMATCH` | `src/docxmgr/assets.py:378`、`:629` |
| `sha256` | **生效**：不符报 `ASSET/HASH-MISMATCH`（error） | 第 6 节 |
| `license` | **生效**：缺 → `ASSET/NO-LICENSE`（warn）；出现在 `deps` 清单里 | `src/docxmgr/assets.py:493` |
| `width_mm` | **只用于分辨率检查**（提交 `6e02f26`）：按每个引用处的显示宽度算有效 DPI，Markdown 的 `{width=…}` 优先，没写才用它。**不改变排版宽度**——清单写 `width_mm = "40"`，产物里各图的宽度与没写时逐项相同 | 第 7 节 |
| `embed` | **生效**（提交 `5c3d887`）：`native`（不写也是它）原生嵌入 + PNG 后备；`png` 只嵌 PNG、不写 `asvg:svgBlip`；`auto` 目前与 `native` 相同 | 第 7 节 |
| `fallback` | **生效**（提交 `5c3d887`）：填 asset ID，指向项目预先审过的 PNG 后备，声明了就用它、不自动转换。后备条目不算"没人用"，文件缺失报 `ASSET/MISSING`；写成路径 → `ASSET/UNKNOWN-ID`（error） | 第 7 节；`src/docxmgr/render/assets.py:88-99` |
| `derived_from` | 只校验引用的 ID 存在 | `src/docxmgr/config/datafiles.py:181` 起 |
| `source`、`privacy`、`note`、`transform` | **只登记**：给人看的标注，不参与任何检查，也不进 `deps` 清单 | `src/docxmgr` 全包内没有读取点 |

字段分组（采纳 `survey-assets.md` §9.2 建议）：A 身份（id/path/media_type/sha256/duplicate_of）· B 几何与字体（view_box/width/height/fonts）· C 来源与许可（source/license/privacy）· D 派生（derived_from/transform/variant_group）· E 文档绑定（referenced_by/status）· F 产物补充（writer_app/is_generated/preview_pdf/revision_counts）。目前写进 schema 的是 A（除 `duplicate_of`）、C 与 D 的 `derived_from` / `transform`；其余分组名是为后续扩展预留的划分。

## 4. LFS 指针与缺资产错误

**指针长什么样。** 走 LFS 的文件在 Git 里只是一个三行的纯文本指针：

```text
version https://git-lfs.github.com/spec/v1
oid sha256:<本体的 sha256>
size <本体的字节数>
```

它通过了"文件存在"的检查，却不是图。`docxmgr` 对每张被引用的图读出字节：长度小于 400 且含指针头即判为
指针，并从指针里取出 `oid` 与 `size`（`src/docxmgr/assets.py:35-37`、`:367`、`:503`）。
**每张图按什么顺序核对**（`src/docxmgr/assets.py` 的 `_check_fact`，`:542` 起；第 1、2、4 条命中即停——
没有本体、或内容与扩展名对不上，就无从核对后面几项）：

| 顺序 | 规则 | 级别 | 触发条件 | 建议栏 |
|---|---|---|---|---|
| 1 | `ASSET/MISSING` | error | 文件不存在 | 看项目 `.gitattributes`（5.7） |
| 2 | `ASSET/LFS-POINTER` | error，不可降级 | 文件是指针 | `git lfs pull --include="<这一个路径>"` |
| 3 | `ASSET/UNREGISTERED` | warn | 没在清单登记 | 去 `assets.toml` 加条目 |
| 4 | `ASSET/UNSUPPORTED-FORMAT` | error | 认不出内容，或扩展名不在 `.png / .jpg / .jpeg / .svg` 之列（哪怕内容认得出） | 把扩展名改成与内容一致 |
| 5 | `ASSET/MEDIA-TYPE-MISMATCH` | warn | 清单声明或扩展名与内容不符 | 改扩展名，或修正清单的 `media_type` |
| 6 | `ASSET/SVG-UNSAFE` | error，不可关闭 | SVG 含脚本、事件属性、`javascript:`、`foreignObject`、外部实体 | 重新导出为纯矢量图形 |
| 7 | `ASSET/SVG-EXTERNAL` | warn | SVG 外链图片 / 字体 / 样式，或带 DOCTYPE | 把外部资源嵌进 SVG，或去掉 DOCTYPE |
| 8 | `ASSET/SVG-FONT-MISSING` | warn | SVG 文字的字体回退链整条都不在项目模板里 | 转曲，或补回退链 |
| 9 | `ASSET/HASH-MISMATCH` | error | 清单登记了 `sha256` 且不符 | 有意更换则更新清单，否则恢复原文件 |
| 10 | `ASSET/LOW-RESOLUTION` | warn | 某个引用处的有效 DPI 低于阈值（按引用处逐处判） | 换高清图或减小显示宽度 |

此外：图片地址是 `http(s)://` → `ASSET/REMOTE-URL`（不下载）；越出项目根 → `ASSET/OUTSIDE-ROOT`；
清单里登记了却没人引用 → `ASSET/UNUSED`（info）；没写 `license` → `ASSET/NO-LICENSE`（warn）；
`fallback` 指向的后备图不在 → `ASSET/MISSING`（error，建议"补上这张后备图，或从清单去掉 fallback"）。
规则定义在 `src/docxmgr/rules_builtin.py:262-338`（`ASSET/CONVERTER-MISSING` 在 `:331`，`ASSET/CONVERT-FAILED` 在 `:669`），总表见 [error-codes.md](error-codes.md)。

**这套诊断是唯一的来源。** `lint`、`assets check`、`build`（渲染前自己对一遍）报的是同一套话，`build` 不再
重复报一遍。渲染层遇到拿不到本体、或不安全的图只静默跳过，**不插占位图**（`src/docxmgr/render/assets.py:25-53`）。
对账层与渲染层用同一个路径解析函数（`src_to_path`，`src/docxmgr/assets.py:309`），清单写 `path_base = "root"` 时
两层的理解一致——以前各写一份，出现过"预检说就绪、构建退出 0、DOCX 里一张图都没有"。
所以预检能看见的，就是构建时会拦下的：指针、缺失、认不出的内容、不支持的扩展名、不安全的 SVG。

**`LFS-POINTER` 一条诊断带齐任务书点名的四样**（场景 `ptr`，见 5.1）：

<!-- cmd: uv run docxmgr -C ptr assets check | id: ptr-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets check
body/03_results.md:19 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:a197d6944504…））

摘要：1 error, 0 warn, 0 info
[退出码 1]
```

- asset ID：`（asset fig-step）`——没进清单的图没有这一段；
- 路径：`assets/step_response.png`；
- 预期类别：`预期 image/png`——清单的 `media_type`，没写则按扩展名推断，所以拿到本体后还能拿内容去对它；
- 最小补拉建议：`git lfs pull --include="assets/step_response.png"`——只拉这一个，不是 `git lfs pull`。
  另附本体大小与 oid 前缀。注意建议栏里命令后面还跟了一段给人看的 oid 注释，复制执行时只取到第二个引号；
  `assets deps` 给出的 `pull_command` 是干净的（5.3）。

同一文件被多处引用只报一次：位置取首处，消息里注明另在几处（场景 `dup`，指针图被 3 处引用）：

<!-- cmd: uv run docxmgr -C dup assets check | id: dup-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C dup assets check
body/02_method.md:42 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB，另在 2 处引用（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:a197d6944504…））

摘要：1 error, 0 warn, 0 info
[退出码 1]
```

**`MISSING` 的建议按事实分两种**（场景 `missing`）：

<!-- cmd: uv run docxmgr -C missing assets check | id: missing-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C missing assets check
body/03_results.md:31 [error] ASSET/MISSING: 图片文件不存在：assets/nameplate.jpg（asset fig-nameplate）（期望：存在 assets/nameplate.jpg；建议：补上文件（它不在项目的 .gitattributes LFS 规则里，拉取没有用））
body/03_results.md:33 [error] ASSET/MISSING: 图片文件不存在：assets/not_yet.png（asset fig-wiring）（期望：存在 assets/not_yet.png；建议：git lfs pull --include="assets/not_yet.png"）

摘要：2 error, 0 warn, 0 info
[退出码 1]
```

| 项目根 `.gitattributes` | 建议 | 理由 |
|---|---|---|
| 有 `filter=lfs` 规则盖到这个文件 | `git lfs pull --include="<路径>"` | 文件在 LFS 里，只是没拉下来 |
| 没有 | 补上文件（它不在项目的 .gitattributes LFS 规则里，拉取没有用） | 文件不在多半是漏加了；叫人去拉取是误导 |

为什么这样分、模式怎么匹配，见 5.7。

**基准模板也会只剩指针。** `document.toml` 的 `[template] path` 指向的 `.docx` 若还是指针，报的是配置类
error `CFG/TEMPLATE-LFS-POINTER`（`src/docxmgr/project.py:110`）——`lint` / `build` / `assets` 都退出 3，
同样给出只拉这一个文件的建议（场景：样例 A 的 `templates/base.docx` 换成指针）：

<!-- cmd: uv run docxmgr -C tpl-ptr assets check | id: tpl-ptr-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C tpl-ptr assets check
<场景目录>\tpl-ptr\document.toml [error] CFG/TEMPLATE-LFS-POINTER: 基准模板是 Git LFS 指针而非本体：templates/base.docx，本体 37.9 kB（oid sha256:f674dbe341c3…）（期望：真实的模板 .docx（二进制）；建议：git lfs pull --include="templates/base.docx"）

摘要：1 error, 0 warn, 0 info
[退出码 3]
```

模板文件不在则是 `CFG/FILE-NOT-FOUND`；内容不是 `.docx` 则是 `CFG/TEMPLATE-HASH-MISMATCH`——都退出 3。
以前模板只剩指针时 `lint` / `assets check` 会直接崩溃（退出 5）、`build` 说"母版被替换"，提交 `45e110a` 改成现在这样。

## 5. 预检与按需拉取

三个子命令都**不联网、不 clone、不读仓库凭据**（H7）——它们只打印 `git lfs pull` 命令，从不执行。
全局选项（`--format`、`-C`、`--quiet`、`--debug`）写在子命令**之前**；`docxmgr assets` 不带子命令只打印用法，
退出 3；子命令名写错（如旧方案里的 `assets fetch`）是用法错误，退出 2。

| 子命令 | 回答什么问题 | 退出码 |
|---|---|---|
| `assets list` | Markdown 引用了哪些图，各在哪个部件的哪一行，磁盘上是什么状态 | 0（配置错 3）——问题用标签表示 |
| `assets check` | 这些图齐不齐、对不对：跑一遍第 4 节的对账，输出诊断 | 0 没有 error；1 有 error；3 配置错或用法错 |
| `assets deps` | 给人或脚本一份依赖清单，附一条"只拉缺的"命令 | 0（配置错 3）——问题在清单里 |

**下面转录用的场景。** 注明"样例 A"的直接跑在 `examples/acceptance-report` 上；其余 `-C` 指向
`.scratch/s4-lfs-docs2/` 下的场景目录（不入库），都是样例 A 的副本加一处刻意的改动：

| 场景 | 相对样例 A 的改动 |
|---|---|
| `ptr` | `.gitattributes` 打开 `*.png filter=lfs`；删掉 `body/02_method.md` 末尾"两档转速对比"一节（让 `step_response.png` 只被引用一次）；`assets/step_response.png` 换成 LFS 指针（oid / size 取自一张 800×600 的合成 PNG，1441103 B） |
| `dup` | 只把 `assets/step_response.png` 换成指针（仍被 3 处引用） |
| `missing` | `.gitattributes` 打开 `*.png filter=lfs`；`body/03_results.md` 末尾加两张图并登记进清单：`assets/nameplate.jpg`（不在任何 LFS 规则里）与 `assets/not_yet.png`（被 `*.png` 规则盖到），两个文件都不存在 |
| `unused` | 清单里多登记一个没人引用的 `fig-extra`（`assets/extra.png`） |
| `h9` | 与 `ptr` 相同，但 `step_response.png` 起先是本体，构建出一份好产物之后才换成指针（第 6 节） |

转录逐字来自实跑，退出码取自 `subprocess.run().returncode`；绝对路径里机器相关的前缀一律写成 `<场景目录>`。
每段转录上方的注释记着产出它的命令、结果编号与代码指纹（`HEAD 短号 + src/docxmgr 内容哈希`）；
代码再改动时整批重跑一遍即可刷新（第 10 节末尾记着做法）。

### 5.1 `assets list`：按部件列出依赖

样例 A 原样。每行是"引用行号、图片路径、asset ID"；就绪的图不加标签，没进清单的图标 `（未登记）`：

<!-- cmd: uv run docxmgr -C examples/acceptance-report assets list | id: ex-list | src: 30c1093+ec9cb2dcfcb0 -->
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
[退出码 0]
```

同一个文件被多处引用时按引用处逐行列出。只给**有问题**的状态加标签——`[LFS 指针（本体未拉取）]`、
`[不存在]`（场景 `ptr`；场景 `missing` 用 `--part ch-results` 只看结果章）：

<!-- cmd: uv run docxmgr -C ptr assets list | id: ptr-list | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets list
图片依赖（按部件；共 2 个文件，2 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
body/03_results.md
  :19   assets/step_response.png  asset fig-step  [LFS 指针（本体未拉取）]
[退出码 0]
```

<!-- cmd: uv run docxmgr -C missing assets list --part ch-results | id: missing-part-list | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C missing assets list --part ch-results
只看了所选部件：没判定哪些资产没人用（去掉 --part 看全项目）
图片依赖（按部件；共 3 个文件，1 个部件引用）
body/03_results.md
  :19   assets/step_response.png  asset fig-step
  :31   assets/nameplate.jpg  asset fig-nameplate  [不存在]
  :33   assets/not_yet.png  asset fig-wiring  [不存在]
[退出码 0]
```

清单里登记了但没有任何 Markdown 引用的，列在最后（场景 `unused`）：

<!-- cmd: uv run docxmgr -C unused assets list | id: unused-list | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C unused assets list
图片依赖（按部件；共 2 个文件，3 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
body/02_method.md
  :42   assets/step_response.png  asset fig-step
  :43   assets/step_response.png  asset fig-step
body/03_results.md
  :19   assets/step_response.png  asset fig-step
清单里登记但没人引用：
  asset fig-extra  assets/extra.png
[退出码 0]
```

### 5.2 `assets check`：依赖预检

不渲染，跑一遍第 4 节的对账，输出诊断与摘要行。样例 A 原样是通过的：

<!-- cmd: uv run docxmgr -C examples/acceptance-report assets check | id: ex-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C examples/acceptance-report assets check
0 error, 0 warn, 0 info
[退出码 0]
```

有指针图时报 `ASSET/LFS-POINTER`、退出 1（转录见第 4 节）。它与 `lint` 报的是**同一套**——同一个项目，
`lint` 给出的是同一行：

<!-- cmd: uv run docxmgr -C ptr lint | id: ptr-lint | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr lint
body/03_results.md:19 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:a197d6944504…））

摘要：1 error, 0 warn, 0 info
[退出码 1]
```

**`check` 能看见的，就是构建时会拦下的**：指针、缺失、认不出的内容、不支持的扩展名、不安全的 SVG 都在这里报
（第 4 节）。只有两样要到转换时才知道、只在 `build` 报：`ASSET/CONVERTER-MISSING`（没装 `resvg-py`）、
`ASSET/CONVERT-FAILED`（第 7 节）。

### 5.3 `assets deps`：资源依赖清单

默认文本格式只给结论和那一条最小补拉命令（场景 `ptr`）：

<!-- cmd: uv run docxmgr -C ptr assets deps | id: ptr-deps | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets deps
图片依赖 2 个；清单里没人引用的 0 个
需要补拉 1 个 LFS 对象（只拉这些，不拉全库）：
  git lfs pull --include="assets/step_response.png"
[退出码 0]
```

"缺失但在 LFS 规则里"的文件也算进待补拉（场景 `missing`：`not_yet.png` 缺失且被 `*.png` 规则盖到；
`nameplate.jpg` 不在规则里，所以不算）：

<!-- cmd: uv run docxmgr -C missing assets deps | id: missing-deps | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C missing assets deps
图片依赖 4 个；清单里没人引用的 0 个
需要补拉 1 个 LFS 对象（只拉这些，不拉全库）：
  git lfs pull --include="assets/not_yet.png"
[退出码 0]
```

`--format json` 给脚本用：每个图片的 `path` / `asset_id` / `used_by`（文件与行号）/ `state`
（`ok` / `pointer` / `missing` / `unknown`）/ `media_type` / `pointer_size` / `license`，外加
`registered_unused`（登记了没人用）、`need_pull`（待补拉的路径）与 `pull_command`。多个路径并进**同一条**命令：

<!-- cmd: uv run docxmgr --format json -C ptr assets deps | id: ptr-deps-json | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr --format json -C ptr assets deps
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
          "file": "body/03_results.md",
          "line": 19
        }
      ],
      "state": "pointer",
      "media_type": null,
      "pointer_size": 1441103,
      "license": "proprietary"
    }
  ],
  "registered_unused": [],
  "need_pull": [
    "assets/step_response.png"
  ],
  "pull_command": "git lfs pull --include=\"assets/step_response.png\""
}
[退出码 0]
```

- `pull_command`：`git lfs pull --include="a,b"`，只列待补拉的路径；没有待补拉时为 `null`。
- `need_pull`：状态为指针、或缺失且在 LFS 规则里的路径。
- `registered_unused`：清单里登记了却没人引用的路径；文本格式下它们列在"没人引用"一行下面（场景 `unused`）：

<!-- cmd: uv run docxmgr -C unused assets deps | id: unused-deps | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C unused assets deps
图片依赖 2 个；清单里没人引用的 1 个
没有待补拉的 LFS 对象。
没人引用（可从清单移除，或确认是否该被某张图用到）：
  assets/extra.png
[退出码 0]
```

- `markdown_only`、`partial`：这份清单是否只读了 Markdown（5.4）、是否只看了部分部件（5.5）。

### 5.4 `--markdown-only`：只看 Markdown，不碰磁盘

新人刚克隆、还没拉 LFS，甚至素材目录都还没同步时，先知道"这个项目要哪些图"。三个子命令都接受这个选项。
此时 `list` 不加任何状态标签（场景 `ptr` 的指针图与 5.1 对比）：

<!-- cmd: uv run docxmgr -C ptr assets list --markdown-only | id: ptr-md-list | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets list --markdown-only
仅看 Markdown：不检查文件是否存在、是否为 LFS 指针（去掉 --markdown-only 做完整预检）
图片依赖（按部件；共 2 个文件，2 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
body/03_results.md
  :19   assets/step_response.png  asset fig-step
[退出码 0]
```

`deps --markdown-only` 的 JSON 里 `state` 一律 `unknown`，`need_pull` 为空、`pull_command` 为 `null`
（下面只留关键行）：

<!-- cmd: uv run docxmgr --format json -C ptr assets deps --markdown-only | id: ptr-md-deps-json | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr --format json -C ptr assets deps --markdown-only
  "markdown_only": true,
…
      "path": "assets/sample.svg",
…
      "state": "unknown",
…
      "path": "assets/step_response.png",
…
      "state": "unknown",
…
  "need_pull": [],
  "pull_command": null
[退出码 0]
```

`check --markdown-only` **不产生任何诊断**——它只收集引用，不做对账，连没登记的图也不报；只多打一行提醒，
退出 0：

<!-- cmd: uv run docxmgr -C ptr assets check --markdown-only | id: ptr-md-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets check --markdown-only
仅看 Markdown：不检查文件是否存在、是否为 LFS 指针（去掉 --markdown-only 做完整预检）
0 error, 0 warn, 0 info
[退出码 0]
```

**它不是"通过"。** `0 error` 只说明"Markdown 里的图片路径都解析得出来"。拿到 LFS 本体之后，去掉这个选项
再预检一次。`--quiet` 会把那行提醒也压掉，只剩 `0 error, 0 warn, 0 info`（第 10 节 L9）。

### 5.5 `--part ID`：只看指定部件（可重复）

<!-- cmd: uv run docxmgr -C ptr assets list --part ch-overview | id: ptr-part-list | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets list --part ch-overview
只看了所选部件：没判定哪些资产没人用（去掉 --part 看全项目）
图片依赖（按部件；共 1 个文件，1 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
[退出码 0]
```

只看部分部件时**不判定"哪些资产没人用"**（那要看全项目），所以文本输出在清单前面打一行说明；
`deps` 的 JSON 里用 `partial: true` 表示（下面只留关键行）：

<!-- cmd: uv run docxmgr --format json -C ptr assets deps --part ch-overview | id: ptr-part-deps-json | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr --format json -C ptr assets deps --part ch-overview
  "partial": true,
…
      "path": "assets/sample.svg",
…
      "state": "ok",
…
  "need_pull": [],
  "pull_command": null
[退出码 0]
```

部件 ID 见 `document.toml` 的 `[[parts]]`（或 `assets list` 输出里的文件名对应的部件）。没有 Markdown 源文件的
部件（封面、目录等）不是图片依赖的来源；ID 不存在同理——都是退出 3，错误信息走标准错误：

<!-- cmd: uv run docxmgr -C ptr assets list --part toc | id: ptr-part-toc | src: 30c1093+ec9cb2dcfcb0 | stderr: 1 行 -->
```console
> uv run docxmgr -C ptr assets list --part toc
错误：--part toc 是没有 Markdown 源文件的部件，不是图片依赖的来源
[退出码 3]
```

<!-- cmd: uv run docxmgr -C ptr assets list --part nope | id: ptr-part-nope | src: 30c1093+ec9cb2dcfcb0 | stderr: 1 行 -->
```console
> uv run docxmgr -C ptr assets list --part nope
错误：--part 没有匹配到任何部件（部件 ID 见 document.toml 的 [[parts]]）
[退出码 3]
```

### 5.6 "最小补拉"是什么意思

- **只拉缺的**：`need_pull` 里只有状态不是"就绪"的 LFS 文件；就绪的图、不走 LFS 的文件都不在里面。
- **只拉这份报告要用的**：仓库里走 LFS 但报告不引用的文件（原始录像、别的分支的图）不会被拉。
- **一条命令**：多个路径用逗号并进同一个 `--include="a,b"`；`git lfs` 按 gitignore 的通配规则匹配 `--include` 里的路径。
- **工具不执行**：`docxmgr` 里没有网络调用，资产相关模块也不起子进程，`git lfs pull` 只作为字符串出现
  （`src/docxmgr/assets.py:536`、`src/docxmgr/project.py:114`、`src/docxmgr/commands/assets.py:230`）。
  命令由人在有网络和凭据的环境里自己敲，凭据既不经过工具，也不经过模型。

用真实的 git-lfs 验证过（版本见下；仓库建在 `.scratch/` 里，没有推送到任何远端）。`git lfs ls-files` 里
`*` 表示本体已在工作区，`-` 表示还是指针：

<!-- cmd: git --version | id: git-version | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git --version
git version 2.55.0.windows.4
[退出码 0]
```

<!-- cmd: git lfs version | id: git-lfs-version | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git lfs version
git-lfs/3.7.1 (GitHub; windows amd64; go 1.25.1; git b84b3384)
[退出码 0]
```

仓库里两张图走 LFS，其中 `assets/raw/frame_0001.png` 报告并不引用（`git add` 时 clean 过滤器把它换成指针、`git commit` 进库）：

<!-- cmd: git lfs ls-files | id: lfs-ls-work | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git lfs ls-files
0fcf3c330f * assets/raw/frame_0001.png
a197d69445 * assets/step_response.png
[退出码 0]
```

跳过 smudge 克隆——工作区里只有指针：

<!-- cmd: GIT_LFS_SKIP_SMUDGE=1 git clone -q lfs/work lfs/clone | id: lfs-clone-skip | src: 30c1093+ec9cb2dcfcb0 -->
```console
> GIT_LFS_SKIP_SMUDGE=1 git clone -q lfs/work lfs/clone

[退出码 0]
```

<!-- cmd: git lfs ls-files | id: lfs-ls-clone | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git lfs ls-files
0fcf3c330f - assets/raw/frame_0001.png
a197d69445 - assets/step_response.png
[退出码 0]
```

`assets/step_response.png` 的内容就是第 4 节那三行（`git lfs pointer --check --file …` 退出 0）：

<!-- cmd: Get-Content assets/step_response.png | id: lfs-pointer-text | src: 30c1093+ec9cb2dcfcb0 -->
```console
> Get-Content assets/step_response.png
version https://git-lfs.github.com/spec/v1
oid sha256:a197d69445049c55e84da1de80a22e015345e56ef3286fdc8b5b3a013c2584f9
size 1441103
[退出码 0]
```

`docxmgr` 报指针（与 5.1 的 `ptr` 场景同一行诊断），`deps` 给出最小补拉：

<!-- cmd: uv run docxmgr -C lfs/clone assets deps | id: lfs-deps | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C lfs/clone assets deps
图片依赖 2 个；清单里没人引用的 0 个
需要补拉 1 个 LFS 对象（只拉这些，不拉全库）：
  git lfs pull --include="assets/step_response.png"
[退出码 0]
```

原样执行它（成功时同样没有输出），再看清点：只有报告要用的那一个变成了本体，`assets/raw/frame_0001.png` 仍是指针——**没有拉全库**：

<!-- cmd: git lfs pull --include="assets/step_response.png" | id: lfs-pull | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git lfs pull --include="assets/step_response.png"

[退出码 0]
```

<!-- cmd: git lfs ls-files | id: lfs-ls-after | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git lfs ls-files
0fcf3c330f - assets/raw/frame_0001.png
a197d69445 * assets/step_response.png
[退出码 0]
```

复检通过，可以构建：

<!-- cmd: uv run docxmgr -C lfs/clone assets check | id: lfs-check-after | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C lfs/clone assets check
0 error, 0 warn, 0 info
[退出码 0]
```

<!-- cmd: uv run docxmgr -C lfs/clone build | id: lfs-build-after | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C lfs/clone build
0 error, 0 warn, 0 info
已生成 <场景目录>\lfs\clone\build\acceptance-report.docx
[退出码 0]
```

**在 Git 一侧限定范围**（与 `docxmgr` 无关，但常搭配用）：仓库可以提交一个 `.lfsconfig`
（`[lfs] fetchinclude = "assets/*.png"`），之后每次克隆、检出只下载匹配的 LFS 对象。上面的仓库带了这个文件；
不跳过 smudge 直接克隆，得到的同样是"报告要的是本体、其余是指针"：

<!-- cmd: git lfs ls-files | id: lfs2-ls | src: 30c1093+ec9cb2dcfcb0 -->
```console
> git lfs ls-files
0fcf3c330f - assets/raw/frame_0001.png
a197d69445 * assets/step_response.png
[退出码 0]
```

### 5.7 `MISSING` 的建议为什么看 `.gitattributes`

文件不存在时，工具不去猜：先看项目里各级 `.gitattributes` 有没有盖到它的 `filter` 规则
（`src/docxmgr/assets.py:231` `lfs_tracked`）。

- 有 → 文件在 LFS 里，只是没拉下来 → `git lfs pull --include="<路径>"`；
- 没有 → 文件不在多半是漏加了（被 `.gitignore` 挡了、没提交），拉取什么也拉不到 → "补上文件（…拉取没有用）"。

`LFS-POINTER` 相反，不看 `.gitattributes`：指针本身就是"它在 LFS 里"的证据。

匹配规则尽量照搬 git。模式按 gitignore 的语义解释（提交 `3855f7c`）——含 `/` 的模式锚定到 `.gitattributes`
所在目录，`*` 不跨目录，`**` 跨目录，`?` 匹配单个字符；只认 `filter=lfs`（开）与 `-filter`（关）两个属性，
`diff=lfs`、`merge=lfs` 不算数；各级 `.gitattributes` 按"根 → 文件所在目录"拼接，最后一个匹配的说了算
（提交 `a37131a`）。缺的都是 `assets/gen/big.png`，实跑结果：

| 规则写在哪、怎么写 | 建议 |
|---|---|
| 项目根：`*.png filter=lfs diff=lfs merge=lfs -text` | 拉取（第 4 节的 `not_yet.png`） |
| 项目根：`assets/gen/*.png filter=lfs …` | 拉取 |
| 项目根：`assets/**/*.png filter=lfs …` | 拉取 |
| 项目根：`big.* filter=lfs …` | 拉取 |
| 项目根：`assets/gen/big.png filter=lfs …`（精确路径） | 拉取 |
| 项目根：`big.png filter=lfs …`（文件名） | 拉取 |
| 项目根：`*.png text eol=lf`（不是 LFS 规则） | 补上文件 |
| 项目根先写 `*.png filter=lfs …`，后写 `assets/gen/big.png -filter` | 补上文件（后面的规则说了算） |
| 上一级目录 `assets/.gitattributes`：`*.png filter=lfs …` | 拉取 |
| 文件所在目录 `assets/gen/.gitattributes`：`*.png filter=lfs …` | 拉取 |
| 项目根 `*.png filter=lfs …`，文件所在目录再写 `big.png -filter` | 补上文件（更深的目录说了算） |
| 项目根 `*.png -filter`，文件所在目录再写 `*.png filter=lfs …` | 拉取（更深的目录说了算） |

带目录的写法一例：

<!-- cmd: uv run docxmgr -C rule-dir-slash assets check | id: rule-dir-slash | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C rule-dir-slash assets check
body/03_results.md:27 [error] ASSET/MISSING: 图片文件不存在：assets/gen/big.png（期望：存在 assets/gen/big.png；建议：git lfs pull --include="assets/gen/big.png"）

摘要：1 error, 0 warn, 0 info
[退出码 1]
```

规则写在文件所在目录也一样认（场景 `rule-subdir`：项目根没有 LFS 规则，`assets/gen/.gitattributes` 写
`*.png filter=lfs …`）：

<!-- cmd: uv run docxmgr -C rule-subdir assets check | id: rule-subdir | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C rule-subdir assets check
body/03_results.md:27 [error] ASSET/MISSING: 图片文件不存在：assets/gen/big.png（期望：存在 assets/gen/big.png；建议：git lfs pull --include="assets/gen/big.png"）

摘要：1 error, 0 warn, 0 info
[退出码 1]
```

后三行依赖提交 `a37131a`、`bad061c`：各级目录的 `.gitattributes` 都读，按 git 的语义决定——更深的目录优先于
上一层，同一份文件里后面的覆盖前面的。

只认项目自己声明的，与"核心不认识具体项目"（H6）一致。注意这只影响**建议**；文件真在不在、是不是指针，
与 `.gitattributes` 怎么写无关。模式的边角（反斜杠转义、字符类 `[...]` 的完整语义）没有实现。

### 5.8 退出码一览（`subprocess` 实测）

| 情形 | `list` | `check` | `deps` |
|---|---|---|---|
| 全部就绪（样例 A） | 0 | 0 | 0 |
| 有指针图或缺图（`ptr` / `missing`） | 0 | 1 | 0 |
| 只有 warn / info（`unused`、分辨率不足） | 0 | 0 | 0 |
| `--markdown-only`（`ptr`） | 0 | 0 | 0 |
| `--format json`（`ptr`） | 0 | 1 | 0 |
| `--format github`（`ptr`） | 0 | 1 | 0 |
| 项目配置有 error（模板 sha256 不符） | 3 | 3 | 3 |
| 不在项目内 | 3 | 3 | 3 |

脚本要判断"能不能构建"，看 `check` 的退出码，或 `check --format json` 里的 `summary.error` 与 `diagnostics`；
要拉什么看 `deps` 的 `need_pull`。`list` 与 `deps` 遇到坏图也退出 0——它们是清单，不是判定（`deps` 的 JSON 里
`diagnostics` 恒为空，问题用 `state` / `need_pull` 表示）。

### 5.9 `--format` 与 `--quiet`

三个子命令在 `--format json` 下各有各的形状（提交 `da61884`）：`list` 是诊断 + `assets`（谁引用了什么）；
`check` 只有诊断；`deps` 是依赖清单 + `need_pull` + `pull_command`（5.3）。`--format github` 只对诊断有意义：
`check` 输出 GitHub Actions 注解，`lint` 同理；`list` / `deps` 没有诊断可标注，退回文本：

<!-- cmd: uv run docxmgr --format github -C ptr assets check | id: ptr-gh-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr --format github -C ptr assets check
::error file=body/03_results.md,line=19::title=ASSET/LFS-POINTER::文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB
[退出码 1]
```

`--quiet` 现在只压提示行，结果行照常输出（`list` 的清单、`deps` 的补拉命令都在）。被压掉的两行提示值得知道：
`--part` 的"只看了所选部件…"与 `check --markdown-only` 的"仅看 Markdown：不检查…"。所以
`--quiet -C ptr assets check --markdown-only` 只剩一行摘要：

<!-- cmd: uv run docxmgr --quiet -C ptr assets check --markdown-only | id: ptr-quiet-md-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr --quiet -C ptr assets check --markdown-only
0 error, 0 warn, 0 info
[退出码 0]
```

脚本里不要对 `--markdown-only` 用 `--quiet`——那行摘要看起来像通过（第 10 节）。

## 6. 离线复建

目标：一台**没有网络、没有仓库凭据，或者连 git-lfs 都没装**的机器，也能把报告构建出来；并且在缺图的
情况下不会"假成功"。

**先弄清手上有什么。** 克隆下来的工作区可能是三种状态之一，`assets list` 的标签直接告诉你属于哪种：

| 手上的情况 | 工作区里是什么 | `assets list` | 怎么办 |
|---|---|---|---|
| 完整克隆，或已经 `git lfs pull` 过 | 本体 | 没有标签 | `assets check` 通过就 `build` |
| 跳过 smudge 的克隆（`GIT_LFS_SKIP_SMUDGE=1`）、只拉了一部分、或者机器上没装 git-lfs（检出时指针原样落盘） | 指针 | `[LFS 指针（本体未拉取）]` | 有网有凭据：按 `deps` 给的命令补拉（5.6）；没有：走下面的离线路径 |
| 文件根本没进仓库（没提交、被 `.gitignore` 挡了） | 没有 | `[不存在]` | 补文件；"拉取没有用" |

**离线路径，按顺序做：**

1. **只读 Markdown，先看依赖。** 不碰磁盘、不需要任何素材，这是还没拿到本体时唯一有意义的一步：

<!-- cmd: uv run docxmgr -C ptr assets list --markdown-only | id: ptr-md-list | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C ptr assets list --markdown-only
仅看 Markdown：不检查文件是否存在、是否为 LFS 指针（去掉 --markdown-only 做完整预检）
图片依赖（按部件；共 2 个文件，2 个部件引用）
body/01_overview.md
  :5    assets/sample.svg  asset fig-arch
body/03_results.md
  :19   assets/step_response.png  asset fig-step
[退出码 0]
```

   要一份能发给别人的清单就用 `deps --markdown-only`：`assets[].path` 与 `asset_id` 就是要素的文件。
   `check --markdown-only` 的 `0 error` **不是通过**（5.4）。

2. **把本体弄进来。** 工具不关心文件是怎么到的：有仓库访问权限的同事在自己的克隆里执行
   `git lfs pull --include="<deps 给的路径列表>"`（要做全量镜像就 `git lfs fetch --all`），把 `assets/`
   目录按原相对路径拷过来（U 盘、内网共享都可以）。文件是否完好由清单的 `sha256` 把关——拷坏了、拿错了
   版本都会被 `ASSET/HASH-MISMATCH` 拦下（场景：清单登记的 sha256 与文件不符）：

<!-- cmd: uv run docxmgr -C hashbad assets check | id: hashbad-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C hashbad assets check
assets.toml:12 [error] ASSET/HASH-MISMATCH: 资产 fig-step 内容与清单登记的 sha256 不符：assets/step_response.png（期望：000000000000…；建议：源图被替换过。若确属有意更换：更新清单 sha256 并记录来源与版本；否则恢复原文件）  ⟪5672b8b8a107…⟫

摘要：1 error, 0 warn, 0 info
[退出码 1]
```

   没有登记 `sha256` 的图只核对"是不是指针、内容认不认得"，所以离线传递的素材建议都登记校验值。

3. **去掉 `--markdown-only` 做完整预检。** `lint` / `assets check` 如实报 `LFS-POINTER`、`MISSING`，有 error
   退出 1，不会因为"文件存在"而放行（第 4 节）。基准模板本身是指针时报 `CFG/TEMPLATE-LFS-POINTER`，退出 3。

4. **构建。** `build` 遇到指针图或缺图时报 error、退出 1，并且**不写出产物**——`build/` 里上一次的有效
   产物原样保留，临时文件也不留（H9）。实测：先正常构建一份（场景 `h9`，与 `ptr` 相同但图还是本体），
   记下产物的 sha256；把图换成指针再 `build`——产物一个字节没动，目录里也没有多出文件：

<!-- cmd: uv run docxmgr -C h9 build | id: h9-good-build | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C h9 build
0 error, 0 warn, 0 info
已生成 <场景目录>\h9\build\acceptance-report.docx
[退出码 0]
```

<!-- cmd: uv run python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:16])" h9/build/acceptance-report.docx | id: h9-good-hash | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:16])" h9/build/acceptance-report.docx
49160ecf2280dc32
[退出码 0]
```

<!-- cmd: uv run docxmgr -C h9 build | id: h9-build | src: 30c1093+ec9cb2dcfcb0 | stderr: 1 行 -->
```console
> uv run docxmgr -C h9 build
body/03_results.md:19 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:a197d6944504…））

摘要：1 error, 0 warn, 0 info
未构建：有 error，产物未写出（上一次的产物保持不动）——有诊断未通过。
[退出码 1]
```

<!-- cmd: uv run python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:16])" h9/build/acceptance-report.docx | id: h9-after | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:16])" h9/build/acceptance-report.docx
49160ecf2280dc32
[退出码 0]
```

<!-- cmd: uv run python -c "import os,sys; print(sorted(os.listdir(sys.argv[1])))" h9/build | id: h9-ls | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import os,sys; print(sorted(os.listdir(sys.argv[1])))" h9/build
['acceptance-report.build.json', 'acceptance-report.docx', 'acceptance-report.pdf']
[退出码 0]
```

   确实要一份"缺图也要"的版本时加 `--keep-going`，它才写出产物，缺图处只剩题注。对比三次清点
   （`python -c` 那几行依次打印：`word/media/` 里的文件数、原生 SVG 标记数、`<w:drawing>` 数）：

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" h9/build/acceptance-report.docx | id: h9-good-msd | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" h9/build/acceptance-report.docx
3 1 2
[退出码 0]
```

<!-- cmd: uv run docxmgr -C h9 build --keep-going | id: h9-keep | src: 30c1093+ec9cb2dcfcb0 | stderr: 1 行 -->
```console
> uv run docxmgr -C h9 build --keep-going
body/03_results.md:19 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:a197d6944504…））

摘要：1 error, 0 warn, 0 info
构建完成，但有诊断未通过。
[退出码 1]
```

<!-- cmd: uv run python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:16])" h9/build/acceptance-report.docx | id: h9-keep-after | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:16])" h9/build/acceptance-report.docx
7eab39ffeef2d2b9
[退出码 0]
```

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" h9/build/acceptance-report.docx | id: h9-keep-msd | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" h9/build/acceptance-report.docx
2 1 1
[退出码 0]
```

   注意 `--keep-going` 写出的缺图版本会**替换**上一次的好产物——上一次的产物到这一步才被覆盖。

5. **验收不认旧产物。** 构建失败后 `verify --build` 不会拿 `build/` 里的旧 DOCX 充数，docx 级如实标为未验证：

<!-- cmd: uv run docxmgr -C h9 verify --build | id: h9-verify-build | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C h9 verify --build
body/03_results.md:19 [error] ASSET/LFS-POINTER: 文件是 Git LFS 指针而非本体：assets/step_response.png（asset fig-step），预期 image/png，本体 1.4 MB（期望：真实图片内容（二进制）；建议：git lfs pull --include="assets/step_response.png"  （oid sha256:a197d6944504…））
- [warn] PDF/NOT-VERIFIED: PDF 级检查未执行（期望：有渲染后端或显式 --levels pdf）

摘要：1 error, 1 warn, 0 info
已验证级别：source
未验证项：
  - docx 级（构建产物（本次有 1 个 error，未写出；上一次的产物保持不动——加 --keep-going 才强制写出））
  - 构建产物（本次有 1 个 error，未写出；上一次的产物保持不动——加 --keep-going 才强制写出）
  - pdf 级（未要求）
[退出码 1]
```

整个过程 `docxmgr` 不联网、不 clone、不读凭据（H7）；唯一碰网络的是人自己敲的 `git lfs …`。

**没装 git-lfs 的机器。** 克隆时 Git 不做指针转换，工作区里就是第 4 节那三行文本。`docxmgr` 判断指针只看
文件内容，与 git-lfs 装没装无关，照常报 `LFS-POINTER`。可以先 `uv sync` 建好环境，用
`assets deps --markdown-only` 把依赖清单发给别人，等素材到了再从第 2 步继续。

**仍然要知道的边界**（详见第 10 节）：`--quiet` 会压掉 `check --markdown-only` 的提醒行，脚本里别这么搭；
没登记 `sha256` 的素材只核对"是不是指针、内容认不认得"，离线传递的素材建议都登记校验值。

## 7. SVG 策略与安全

- **怎么嵌由清单决定，不靠文件名**（`src/docxmgr/render/assets.py:63-99`，提交 `5c3d887`）：
  - `embed = "native"`（不写也是它）：原生嵌入——python-docx 直写 `asvg:svgBlip` 并附一份 PNG 后备，已验证 Word 渲染为矢量；
  - `embed = "png"`：只嵌 PNG、不写 `asvg:svgBlip`，给不支持原生 SVG 的查看器用；
  - `embed = "auto"`：目前与 `native` 相同。缺转换器时不会自动降级，而是报 `ASSET/CONVERTER-MISSING`（error）并跳过这张图；
  - `fallback = "<asset ID>"`：项目预先审过的高分辨率 PNG 后备（任务书的"经批准高分辨率 PNG 或其他后备"）。声明了就用它、不再自动转换；没声明时由转换器生成 PNG 后备到缓存。填的是 asset ID，不是路径。

  实跑对比（场景都是样例 A 的副本，只改清单）。`python -c` 那几行打印 `word/media/` 里的文件与字节数，
  或依次打印 `word/media/` 文件数、`asvg:svgBlip` 标记数、`<w:drawing>` 数：

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print(sorted((i.filename, i.file_size) for i in z.infolist() if i.filename.startswith('word/media/')))" ok/build/acceptance-report.docx | id: ok-media | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print(sorted((i.filename, i.file_size) for i in z.infolist() if i.filename.startswith('word/media/')))" ok/build/acceptance-report.docx
[('word/media/image1.png', 13276), ('word/media/image1.svg', 1098), ('word/media/image2.png', 9993)]
[退出码 0]
```

  清单写 `embed = "png"`——SVG 没有进产物，只剩转换出的 PNG：

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print(sorted((i.filename, i.file_size) for i in z.infolist() if i.filename.startswith('word/media/')))" embed-png/build/acceptance-report.docx | id: embed-png-media | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print(sorted((i.filename, i.file_size) for i in z.infolist() if i.filename.startswith('word/media/')))" embed-png/build/acceptance-report.docx
[('word/media/image1.png', 13276), ('word/media/image2.png', 9993)]
[退出码 0]
```

  清单写 `fallback = "fig-arch-png"`（登记的另一张 PNG）——后备换成了清单指定的那张，没有走转换器：

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print(sorted((i.filename, i.file_size) for i in z.infolist() if i.filename.startswith('word/media/')))" fallback-id/build/acceptance-report.docx | id: fallback-id-media | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print(sorted((i.filename, i.file_size) for i in z.infolist() if i.filename.startswith('word/media/')))" fallback-id/build/acceptance-report.docx
[('word/media/image1.png', 6142), ('word/media/image1.svg', 1098), ('word/media/image2.png', 9993)]
[退出码 0]
```

  `fallback` 再加 `embed = "png"`，以及 `embed = "auto"`：

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" fallback-png/build/acceptance-report.docx | id: fallback-png-msd | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" fallback-png/build/acceptance-report.docx
2 0 4
[退出码 0]
```

<!-- cmd: uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" embed-auto/build/acceptance-report.docx | id: embed-auto-msd | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); d=z.read('word/document.xml').decode(); print(len([n for n in z.namelist() if n.startswith('word/media/')]), d.count('asvg:svgBlip'), d.count('<w:drawing>'))" embed-auto/build/acceptance-report.docx
3 1 4
[退出码 0]
```

- **安全规则**：`ASSET/SVG-UNSAFE`（error，不可关闭）——`<script>`、事件属性（`onload=` 等）、`javascript:`、`foreignObject`、
  外部实体；`ASSET/SVG-EXTERNAL`（warn）——外链的图片 / 字体 / 样式、DOCTYPE（旧实现的 70 份 SVG 里有 10 份带 DOCTYPE、
  1 份外链 CSS）。这两条读字节就能判，归对账层（提交 `bad061c`）：`lint` / `assets check` 就报，`build` 不重复报，
  渲染层照样拒绝嵌入。场景：引用一个带 `<script>` 的 SVG——

<!-- cmd: uv run docxmgr -C unsafe-svg assets check | id: unsafe-svg-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C unsafe-svg assets check
body/03_results.md:27 [error] ASSET/SVG-UNSAFE: SVG 含脚本 / 事件属性 / 外部实体：assets/bad.svg（期望：不含 <script>、on* 事件、foreignObject、<!ENTITY；建议：重新导出为纯矢量图形；SVG 由工具生成时关闭脚本与交互选项）
body/03_results.md:27 [warn] ASSET/UNREGISTERED: 图片未在资源清单登记：assets/bad.svg（期望：在 assets.toml 增加 [[assets]] 条目（稳定 ID、许可、来源））

摘要：1 error, 1 warn, 0 info
[退出码 1]
```

<!-- cmd: uv run docxmgr -C unsafe-svg build | id: unsafe-svg-build | src: 30c1093+ec9cb2dcfcb0 | stderr: 1 行 -->
```console
> uv run docxmgr -C unsafe-svg build
body/03_results.md:27 [error] ASSET/SVG-UNSAFE: SVG 含脚本 / 事件属性 / 外部实体：assets/bad.svg（期望：不含 <script>、on* 事件、foreignObject、<!ENTITY；建议：重新导出为纯矢量图形；SVG 由工具生成时关闭脚本与交互选项）
body/03_results.md:27 [warn] ASSET/UNREGISTERED: 图片未在资源清单登记：assets/bad.svg（期望：在 assets.toml 增加 [[assets]] 条目（稳定 ID、许可、来源））

摘要：1 error, 1 warn, 0 info
未构建：有 error，产物未写出（上一次的产物保持不动）——有诊断未通过。
[退出码 1]
```

- **中文字体**：SVG 内活文本在渲染环境缺字体时会回退——`ASSET/SVG-FONT-MISSING`（warn，归对账层，`lint` /
  `assets check` 就报）拿项目基准模板里登记的字体作依据：某条 `font-family` 回退链整条都不在模板字体里才报；
  PDF 级的 `FONT-UNEXPECTED` 负责发现"这台机器到底有没有"。文档建议线图转曲，或登记字体依赖。
  `fallback = "fig-arch-png"` 指向的后备图不在时，报 `ASSET/MISSING`（error，位置落在清单里那条后备条目上）：
  场景 `fallback-missing`（声明了 `fallback`、登记了 `fig-arch-png`，文件不存在）——

<!-- cmd: uv run docxmgr -C fallback-missing assets check | id: fallback-missing-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C fallback-missing assets check
assets.toml:20 [error] ASSET/MISSING: 图片文件不存在：assets/architecture.png（asset fig-arch-png，是 fig-arch 的 fallback）（期望：存在 assets/architecture.png；建议：补上这张后备图，或从清单去掉 fallback）

摘要：1 error, 0 warn, 0 info
[退出码 1]
```
- **扩展名**：渲染层按扩展名决定一张图能不能嵌。内容认得出、扩展名却不在 `.png / .jpg / .jpeg / .svg` 之列的图
  （`x.gif` 实为 PNG）以前会被静默丢掉而 `build` 退出 0；现在对账层报 `ASSET/UNSUPPORTED-FORMAT`（error，
  提交 `bad061c`）。场景：把一张 PNG 改名叫 `assets/x.gif` 引用——

<!-- cmd: uv run docxmgr -C gif-png assets check | id: gif-png-check | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C gif-png assets check
body/03_results.md:27 [warn] ASSET/UNREGISTERED: 图片未在资源清单登记：assets/x.gif（期望：在 assets.toml 增加 [[assets]] 条目（稳定 ID、许可、来源））
body/03_results.md:27 [error] ASSET/UNSUPPORTED-FORMAT: 不支持的图片扩展名 .gif（实际内容 image/png）：assets/x.gif（期望：扩展名为 .png / .jpg / .jpeg / .svg，且内容与扩展名一致；建议：把扩展名改成 .png 再引用）

摘要：1 error, 1 warn, 0 info
[退出码 1]
```

- **分辨率**：栅格图按显示宽度算有效 DPI（像素宽 ÷ 显示宽度），**按每个引用处各判一次**——同一张图被不同宽度引用时
  有效 DPI 不同。显示宽度取 Markdown 的 `{width=…}`，没写则取清单的 `width_mm`，两处都没有就不判。阈值取 profile 的
  `[assets.raster].min_dpi`（默认 150；两套内置 profile 未设置；`src/docxmgr/config/profile.py:167`）。清单登记
  `width_mm = "120"`、图 500 px 宽 → 106 dpi，低于阈值：

<!-- cmd: uv run docxmgr -C lowres-ctrl assets check | id: lowres-ctrl | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C lowres-ctrl assets check
body/03_results.md:27 [warn] ASSET/LOW-RESOLUTION: 资产 fig-res 在 120 mm 宽下仅 106 dpi（500×800 px），低于阈值 150 dpi（默认；可在 profile 的 [assets.raster] 调整）（期望：≥ 150 dpi；建议：换更高分辨率源图，或减小显示宽度；质量要求不同可在 profile 的 [assets.raster] 调 min_dpi）  ⟪显示宽度来自 清单的 width_mm⟫

摘要：0 error, 1 warn, 0 info
[退出码 0]
```

  宽度写在 Markdown 里（`{#fig:res width=120mm}`）、清单没登记 `width_mm`：数值一样，诊断落在那个引用处，
  末尾的来源说明指向 Markdown——

<!-- cmd: uv run docxmgr -C lowres-md assets check | id: lowres-md | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run docxmgr -C lowres-md assets check
body/03_results.md:27 [warn] ASSET/LOW-RESOLUTION: 资产 fig-res 在 120 mm 宽下仅 106 dpi（500×800 px），低于阈值 150 dpi（默认；可在 profile 的 [assets.raster] 调整）（期望：≥ 150 dpi；建议：换更高分辨率源图，或减小显示宽度；质量要求不同可在 profile 的 [assets.raster] 调 min_dpi）  ⟪显示宽度来自 Markdown 的 width⟫

摘要：0 error, 1 warn, 0 info
[退出码 0]
```

- **转换缓存**：键 = sha256(svg 内容) 的前 24 位十六进制（`src/docxmgr/render/assets.py:125-127`），写在系统临时目录的
  `docxmgr-svg-cache/` 下——**不按 basename、不按 mtime**（旧实现的串图根源），同名不同内容的图不会互换。转换参数目前是
  常量（宽 1600、白底），所以键里不含参数与转换器版本今天仍正确；resvg 升级后会命中旧缓存（第 10 节 L3）。
  转换器：`resvg-py`（可选 extra `svg`），缺失报 `ASSET/CONVERTER-MISSING` 并给安装命令——这是只在 `build` 才报的两条之一。
- **清单的 `width_mm` 不改变排版宽度**：只给 fig-step 写 `width_mm = "40"`，产物里各图宽度与没写时逐项相同
  （`python -c` 打印各图显示宽度，毫米）：

<!-- cmd: uv run python -c "import zipfile,sys,re; d=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode(); print([round(int(x)/36000,1) for x in re.findall(r'<wp:extent cx=.(\d+).', d)])" ok/build/acceptance-report.docx | id: ok-ext | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys,re; d=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode(); print([round(int(x)/36000,1) for x in re.findall(r'<wp:extent cx=.(\d+).', d)])" ok/build/acceptance-report.docx
[100.0, 81.0, 81.0, 120.0]
[退出码 0]
```

<!-- cmd: uv run python -c "import zipfile,sys,re; d=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode(); print([round(int(x)/36000,1) for x in re.findall(r'<wp:extent cx=.(\d+).', d)])" width-mm/build/acceptance-report.docx | id: width-mm-ext | src: 30c1093+ec9cb2dcfcb0 -->
```console
> uv run python -c "import zipfile,sys,re; d=zipfile.ZipFile(sys.argv[1]).read('word/document.xml').decode(); print([round(int(x)/36000,1) for x in re.findall(r'<wp:extent cx=.(\d+).', d)])" width-mm/build/acceptance-report.docx
[100.0, 81.0, 81.0, 120.0]
[退出码 0]
```

## 8. `.gitattributes` 模板（项目按需开启）

```gitattributes
# 文本统一 LF
* text=auto eol=lf
*.md text eol=lf
*.toml text eol=lf
*.svg text eol=lf              # 可审阅的文本 SVG 默认普通 Git
# 按需开启（不要给所有 zip/docx/输出默认开 LFS）：
# *.png filter=lfs diff=lfs merge=lfs -text
# *.jpg filter=lfs diff=lfs merge=lfs -text
# templates/*.docx filter=lfs diff=lfs merge=lfs -text
# 机器生成的大 SVG：
# assets/generated/*.svg filter=lfs diff=lfs merge=lfs -text
```

`docxmgr init` 写入的骨架 `.gitattributes` 与此相同：只含文本规则，LFS 行全部注释
（`src/docxmgr/data/scaffold/zh/.gitattributes:1-10`），由项目决定开不开。

**写法与 `docxmgr` 的关系。** 哪些文件走 LFS 是 Git 的事，上面的写法对 Git 都合法。`docxmgr` 只在一处读它：
缺失的文件该不该建议 `git lfs pull`（5.7）。那里按 git 的语义解释——带目录的模式（`templates/*.docx`、
`assets/generated/*.svg`）、各级目录的 `.gitattributes`、`-filter` 取消行都认（提交 `3855f7c`、`a37131a`、`bad061c`）。
两点要留意：

- `.gitattributes` 决定的是**建议**；文件在不在、是不是指针，与它怎么写无关。
- 模式的边角（反斜杠转义、字符类 `[...]` 的完整语义）没有实现；用到这些写法时，建议可能不准。

## 9. 托管 LFS 与自管/私有 LFS 的取舍

Git LFS 永远是两部分：Git 仓库里的**指针**（普通 Git 对象）和 LFS 服务端上的**本体**
（按内容 sha256 寻址）。"放哪儿"只影响后半部分——用**代码托管平台自带的 LFS（托管）**，
还是**自己部署维护的 LFS 端点（自管 / 私有）**。`docxmgr` 对两者一视同仁：它只看工作区里的文件
是不是指针，不认识任何服务端地址，也不读仓库凭据。

| 维度 | 托管（代码托管平台自带的 LFS） | 自管 / 私有 LFS（自建 Git 服务的 LFS、独立 LFS 服务器、对象存储网关） |
|---|---|---|
| 配置成本 | 近乎为零：客户端装 `git-lfs` 并 `git lfs install` 一次，仓库里写 `.gitattributes`（第 8 节）即可；端点地址随远端自动推导 | 要自己部署和维护服务端（多数自建 Git 服务自带 LFS 端点，是否默认开启看各产品文档；或独立 LFS 服务器 / 对象存储网关）：TLS、认证、磁盘或存储桶；端点地址可用 `lfs.url` 指定，写进随仓库提交的 `.lfsconfig` 可免去每人手配；升级、监控、扩容自理 |
| 存储与流量 | 本体占平台配额，下载计流量；多数平台给一定免费额度，超出后需购买或受限制。**每次克隆、每次拉取都是流量**——这正是"只拉缺的"（第 5 节）的用处。计费口径各家不同且会调整，以服务商当前计费为准 | 容量与带宽自己掌握：内网传输不产生平台流量费，大素材更现实；成本变成自己的磁盘 / 机房 / 对象存储费用（用云对象存储做后端时，请求费与出网费以服务商当前计费为准） |
| 备份恢复 | 平台保证对象不丢，但这**不等于你有备份**：仓库或账号被删、额度用尽、服务停摆都可能让本体拿不到。需要可恢复，就定期 `git lfs fetch --all` 把全部对象拉到自己的介质上 | 完全自理：LFS 对象库必须与仓库一起进备份计划，并做恢复演练（恢复后拿清单里的 sha256 与指针的 oid 核对） |
| 权限 | 随仓库权限：能读仓库就能读全部 LFS 对象，没有对象级控制。不能交给外部平台的素材，不应放上去 | 可接单位账号体系（LDAP / SSO 等），按仓库授权；同样通常没有对象级权限——需要更细的粒度，就把素材分仓放 |
| 缺资产时的表现 | 两者一样：工作区里只有指针或文件缺失，`lint` / `assets check` / `build` 报第 4 节的诊断。区别出现在人去执行补拉命令**之后**：托管端报的是认证失败、对象不存在、额度用尽；自管端还可能是服务不可达、证书、内网策略——那时只能走离线复建（第 6 节） | 同左 |
| 适用 | 中小素材、团队已在用该平台、素材允许离开单位 | 大素材、必须留在内网或离线、流量成本敏感、有人负责运维 |

**初版不部署 LFS 服务、不改现有远端、不跑历史迁移、不事先定固定大小门槛**（任务书原话，
`docs/brief.md:86`）。落实到工具上：

- 核心包里没有 LFS 服务端的概念，不替用户执行 `git lfs track`、`git lfs migrate`，也不改远端配置；
- 没有内置的"大于多少就该进 LFS"阈值——旧实现约定里的"二进制 >50 kB"只是它自己的约定，不写进工具；
- 哪些文件走 LFS、何时把历史文件迁进去，都是项目在**自己的仓库里**做的决定，工具只读 `.gitattributes`。

选型时"数百页"不是唯一指标，看**实际依赖与素材体积**：`docxmgr assets deps` 列出每张图被哪里引用、
指针里登记的本体大小，就是做这个判断的底数。

**超大原始数据后置到独立私有归档。** 超大原始录像、仿真全量、CAD 或 SQLite 可后置到独立私有归档
（单位内部归档系统、离线介质或私有对象存储），主仓只保留**数据索引、来源、校验与绘图脚本**；
报告真正要用的图由脚本从归档数据生成，作为普通资产登记进 `assets.toml`。这样主仓的 LFS 只装
"构建要用的东西"，`git lfs pull` 的范围小。DVC / 对象存储可后评估，不是第一版运行前提。

## 10. 已知限制与开放问题

下面是**当前仍然成立**的限制（代码 `30c1093`，2026-12-21 实跑核对）。阶段 4 过程中发现并已修掉的缺陷列在本节
末尾的"已修复"表里，留档备查，不再当作现状。

### 10.1 仍然成立的限制

| # | 限制 | 影响 | 怎么绕 |
|---|---|---|---|
| L1 | **`privacy` 只是标注。** 清单的 `privacy`（public / internal / private）不参与任何检查，也不进 `deps` 清单——它本就是给人、给合规看的，不该影响渲染。同理 `source`、`note`、`transform` 只登记 | 以为写了 `privacy = "private"` 工具就会拦着不让外发——不会 | 把 `privacy` 当元数据维护；要不要外发由人按它判断 |
| L2 | **对账层的诊断固定用规则默认级别**，不走 profile / 项目的级别决议（ADR 008 O6，`docs/open-questions.md` Q17） | 项目把 `ASSET/LOW-RESOLUTION` 设成 `off`，`lint` / `assets check` 照报 | 现状是"宁可多报"；需要关掉某条资产诊断时暂时只能人工过滤规则 ID |
| L3 | **转换缓存的键只含 SVG 内容哈希**，不含转换参数与转换器版本；缓存在系统临时目录、跨项目共享、无淘汰（ADR 008 O10，Q18） | 转换参数今天是常量所以结果正确；升级 `resvg-py` 后会命中旧缓存，后备 PNG 不更新 | 升级转换器后删掉临时目录里的 `docxmgr-svg-cache/` |
| L4 | **PDF 级字体检查仍硬编码一份字体名**（`src/docxmgr/verify.py:666` 的 `_expected_fonts`），与读基准模板的 `project_fonts` 是两套事实源（ADR 008 O11，Q19）；只服务 PDF 级的 `FONT-UNEXPECTED` | 与 H6 不一致；模板换了字体而 PDF 级期望表没跟上时可能误报 | 以 source 级的 `SVG-FONT-MISSING` 为准，PDF 级那条人工复核 |
| L5 | **模板样式只经主题引用字体时**（`w:asciiTheme` 等），`project_fonts` 读不到字体名，`ASSET/SVG-FONT-MISSING` 因"没有依据"不判（ADR 008 O12，Q20；代码阅读，未实验） | 这类模板上 SVG 字体缺失不会被发现 | 保守取舍：宁可不报，不猜。文档建议线图转曲 |
| L6 | **清单 schema 层的诊断（`CFG/SCHEMA`）位置用绝对路径**，语义层用相对名 `assets.toml`——同一文件两种写法（ADR 008 O15，Q21） | 绝对路径让输出依赖机器，不利于金样比对 | 暂无；只影响配置写错时的那几条 |
| L7 | **`.gitattributes` 模式的边角没实现**：宏属性 `[attr]`、否定行 `!path`、反斜杠转义、字符类 `[...]` 的完整语义 | 用到这些写法时，`MISSING` 的建议可能不准（只影响建议，不影响判断） | LFS 规则用朴素的写法：`*.png filter=lfs …`、`目录/*.png`、`目录/**`、精确路径、`-filter` 取消行 |
| L8 | **文本格式的指针诊断，建议栏里带一段人读的 oid 注释**：`git lfs pull --include="…"  （oid sha256:…）`。整行复制去执行会带上多余参数（ADR 008 O14，Q23） | 手快复制整行会报错 | 复制到第二个引号为止；要干净的命令用 `deps --format json` 的 `pull_command` |
| L9 | **`--quiet` 会压掉 `check --markdown-only` 的提醒行**，只剩一行看似通过的摘要（5.9） | 脚本里这么搭会把"没检查"误读成"通过" | 脚本里不要对 `--markdown-only` 用 `--quiet`；判断用退出码之外再看 `deps` 的 `markdown_only` 字段 |
| L10 | **没登记 `sha256` 的素材只核对"是不是指针、内容认不认得"**，不核对"是不是原来那张图" | 离线拷贝的图被人换过而内容仍是合法图片时发现不了 | 离线传递的素材都登记 `sha256`（第 6 节） |
| L11 | **`ASSET/CONVERTER-MISSING` / `CONVERT-FAILED` 只在 `build` 报**：没装 `resvg-py` 时 `lint` / `assets check` 仍通过 | 预检通过、构建才失败 | 新环境先 `uv sync --extra svg`；`check` 之后跑一次 `build` |
| L12 | profile 的 `[assets.svg] policy`、`require_fallback`、`[assets] formats` 三个键**只校验、不生效**（ADR 008 O8 的残留） | 照着改它们没有效果 | SVG 的嵌入方式写在清单条目的 `embed` / `fallback` 上（第 7 节） |
| L13 | **没做的功能**：`assets fetch --plan`（旧方案里的子命令，未实现，写了会报用法错误退出 2）；DVC / 对象存储集成（按任务书不是第一版前提）；LFS 服务端的部署与历史迁移（按任务书不做） | — | 用 `deps` 代替 `fetch --plan` |

### 10.2 阶段 4 发现并已修复的缺陷

这些都由实跑或 ADR 008 的开放问题发现、修复后做了反向验证；列在这里是为了让读过旧版说明的人对得上。

| 现象 | 提交 |
|---|---|
| `lfs_tracked` 不认带目录的 `.gitattributes` 模式（`assets/gen/*.png`、`assets/**/*.png`、`big.*`）→ 缺图时错误地说"拉取没有用" | `3855f7c` |
| 嵌套的 `.gitattributes` 与 `-filter` 取消行不认；文件**自己所在目录**那份被漏读（off-by-one） | `a37131a`、`bad061c` |
| 同一文件多处引用时 `LFS-POINTER` / `MISSING` 逐条重复报 | `97ee4ae` |
| profile 的分辨率阈值没被读，`LOW-RESOLUTION` 恒按 150 dpi | `5e745db` |
| `LOW-RESOLUTION` 只认清单 `width_mm`、不认 Markdown 的 `{width=…}`，且不按引用处判；修复时一度把来源归因改坏（一行缩进） | `6e02f26`、`fc8ad6a` |
| `assets check` 对配置错退出 1（别的命令是 3）；`--part` 下把别的部件在用的图报成"没人用" | `ce66d6f` |
| `need_pull` 不收"缺失但在 LFS 规则里"的文件 | `fe027fd` |
| 指针本体小于 50 kB 时显示"本体 0.0 MB" | `fe027fd` |
| `build` 遇指针图 / 缺图时报 error 却仍覆盖上一次的有效产物（违反 H9） | `1efa98c` |
| 三个子命令的 `--format json` 输出逐字相同；`--format github` 下 `list` / `deps` 为空；`--quiet` 把 `list` / `deps` 的结果整个压掉 | `da61884` |
| 基准模板是 LFS 指针时 `lint` / `assets check` 崩溃（退出 5）、`build` 说"母版被替换"——新规则 `CFG/TEMPLATE-LFS-POINTER` | `45e110a` |
| 清单的 `embed` / `fallback` 只登记不生效 | `5c3d887` |
| `assets.path_base = "root"` 时预检与渲染各解析一套路径：`lint` / `build` 退出 0 而 DOCX 里一张图都没有 | `bad061c` |
| 内容是受支持图片但扩展名不在白名单（`x.gif` 实为 PNG）：`build` 退出 0 而图丢了 | `bad061c` |
| 不安全的 SVG 只在 `build` 报，`lint` / `assets check` 退出 0（预检假绿） | `bad061c` |
| 骨架注释把 `fallback` 写成路径（实际要 asset ID）；配置错时的提示自指（"用 docxmgr assets check 看详情"）且不受 `--quiet` 控制 | `bad061c`、`2a2a40b` |
| `assets list --part` 把"只看了所选部件"的提示打两遍 | `30c1093` |

### 10.3 转录怎么刷新

本文每段转录上方有一行 `<!-- cmd: … | id: … | src: <HEAD 短号>+<src/docxmgr 内容哈希> -->`。代码改动后，在仓库根
依次跑（脚本在 `.scratch/s4-lfs-docs2/`，不入库）：`make_scenarios.py`（重建场景）→ `run.py final.json`
（实跑，退出码取自 `subprocess`，写盘前断言没有 U+FFFD，批次前后比对代码指纹）→ `lfsdemo.py`（真实 git-lfs
端到端）→ `blocks.py refresh`（原位替换转录块）；`blocks.py check` 报"一致 N、不一致 0"即为逐字同步。

## 11. 阶段 4 对照表（任务树 `s4-*`）

任务树 `tree-01e0482b3c731920` 的 `s4` 组原有 12 片叶子，收口时又新增 9 片（都是阶段 4 发现的缺陷与假绿）。
每片对应本文的一节或一个产物：

| 叶子 | 状态 | 产物 / 对应本文 |
|---|---|---|
| `s4-asset-schema` | 已完成 | 第 3 节：资源清单结构与语义校验 `src/docxmgr/config/datafiles.py:13`（`ASSETS_SCHEMA`）、`:124`（`load_assets`） |
| `s4-lfs` | 已完成 | 第 4 节：三方对账 `src/docxmgr/assets.py:328`（`check_assets`）、指针检测 `:367`、`ASSET/LFS-POINTER` / `ASSET/MISSING`（`_check_fact`，`:542` 起）；接进 `lint`（`src/docxmgr/lint.py:135`）与 `build`（`src/docxmgr/render/document.py:102`） |
| `s4-assets-cli` | 已完成 | 第 5 节：`src/docxmgr/commands/assets.py` 的 `assets list / check / deps`、`--markdown-only`、`--part` |
| `s4-gitattributes` | 已完成 | 第 8 节：骨架与样例的 `.gitattributes`（LFS 行全部注释） |
| `s4-svg` | 已完成 | 第 7 节：原生 SVG 嵌入与安全体检（`ASSET/SVG-UNSAFE`、`SVG-EXTERNAL`、`SVG-FONT-MISSING`）；规则定义 `src/docxmgr/rules_builtin.py:262-338` |
| `s4-converter` | 已完成 | 第 7 节：`resvg-py` 转换与内容键缓存 `src/docxmgr/render/assets.py:110` 起；可选依赖 `pyproject.toml:35`（`svg = ["resvg-py>=0.5"]`） |
| `s4-tests` | 已完成 | `tests/test_assets.py`：提交 `02b37ec` 时 22 条，收口时 49 条（HEAD 实数）；含两项目互不污染、`verify --build` 不重复报、缺对象 / 缺转码的失败模拟 |
| `s4-offline` | 本文 | 第 6 节"离线复建" |
| `s4-hosting` | 本文 | 第 9 节"托管 LFS 与自管/私有 LFS 的取舍" |
| `s4-docs` | 已完成 | 阶段 4 报告 `docs/stage-4/README.md`；[ADR 008](decisions/008-资源清单与LFS.md) |
| `s4-dedupe-pointer` | 已完成 | 同一文件多处引用只报一次（`97ee4ae`）；第 4 节 `dup-check` 转录 |
| `s4-gitattr-dir-rules` | 已完成 | `.gitattributes` 模式按 gitignore 语义（`3855f7c`）；第 5.7 节 |
| `s4-h9-build-overwrite` | 已完成 | `build` 有 error 时不覆盖上一次产物（`1efa98c`）；第 6 节 `h9-*` 转录 |
| `s4-dpi-from-profile` | 已完成 | 分辨率阈值从 profile 读（`5e745db`）；第 7 节 |
| `s4-template-pointer-crash` | 已完成 | 模板是指针时如实报告、不崩溃（`45e110a`）；第 4 节 `tpl-ptr-check` |
| `s4-width-from-markdown` | 已完成 | `LOW-RESOLUTION` 认 Markdown 的宽度、按引用处判（`6e02f26`、`fc8ad6a`）；第 7 节 |
| `s4-assets-output` | 已完成 | 三个子命令的输出各自成形（`da61884`）；第 5.9 节 |
| `s4-assets-exit-part` | 已完成 | `check` 配置错退出 3；`--part` 下不判 UNUSED（`ce66d6f`、`2a2a40b`、`30c1093`）；第 5.5、5.8 节 |
| `s4-deps-missing-size` | 已完成 | `need_pull` 收缺失的在管文件；本体大小按 B / kB / MB 显示（`fe027fd`）；第 5.3 节 |
| `s4-embed-honored` | 已完成 | 清单的 `embed` / `fallback` 生效（`5c3d887`）；第 7 节 |
| `s4-gitattr-nested-unset` | 已完成 | 嵌套 `.gitattributes` 与 `-filter`（`a37131a`、`bad061c`）；第 5.7 节 |

本轮实跑另外抓到并已修的四条（上面各叶子之外，提交见 10.2）：嵌套 `.gitattributes` 漏读文件所在目录那一份
（`bad061c`）、`LOW-RESOLUTION` 的宽度归因被改坏（`fc8ad6a`）、配置错时的提示自指（`2a2a40b`）、
`assets list --part` 的提示打两遍（`30c1093`）。

规则数：**157 条 / 114 active / 43 planned**（阶段 4 新增 `CFG/TEMPLATE-LFS-POINTER`；`docxmgr rules list` 只列 active 的那 114 条）。
