# 阶段 4：资源清单与 LFS — 过关报告

> 状态：**已完成**（2026-12-21）。本节只陈述可复核的证据；每个数字都能用下面的命令在本机重现。
> 过程记录：`docs/work-log.md` 2026-12-21 00:35 与 02:05 两节。
> 设计依据：ADR 008（资源清单与 LFS）。
> 提交链（`stage-3` 之后，共 24 个）：`9f834b5` → `769041e` → `508f90b` → `02b37ec` → … → `9d7f718`（文档同步）→
> `1efa98c`（H9）→ `3855f7c` → `97ee4ae` → `5e745db` → `fe027fd` → `ce66d6f` → `45e110a` → `6e02f26` → `da61884` →
> `5c3d887` → `a37131a` → `bad061c` → `0f17acd` → `fc8ad6a` → `a0d85ef` → `a491a33` → 本提交。

## 1. 任务书的过关标准与对应证据

任务书原文（`docs/brief.md:122`）："实现依赖预检、格式/fallback 策略、最小补拉说明和 Git/LFS 示例。"
过关标准："**模拟缺对象/缺转码的失败；两个项目互不污染；不改老仓库 LFS 历史**。"
原则（`brief.md:85–86`）：LFS 本体没拉下来时必须报 **asset ID、路径、预期类别和最小补拉建议**；不给"文件存在"就算通过，
也不塞占位图后交付；默认构建只用本地，不自动 clone 或拉全库，不把仓库凭据发给模型。

| 标准 | 证据 | 命令 |
|---|---|---|
| 缺对象的失败模拟 | 7 种全部命中且各有断言：LFS 指针、假 PNG（实为 JPEG）、低分辨率、哈希不符、未登记、不存在、损坏。指针诊断带任务书点名的四样：`asset fig-photo`、`assets/photo.png`、`预期 image/png`、`git lfs pull --include="assets/photo.png"`，另附本体大小与 oid。**基准模板是 LFS 指针**也有专门一条（`CFG/TEMPLATE-LFS-POINTER`），以前 `lint` 会崩 | `uv run pytest tests/test_assets.py -k "lfs_pointer or each_failure or missing_hint" -q` |
| 缺转码的失败模拟 | 截断的 JPEG 嵌入时 python-docx 抛 `UnrecognizedImageError`；以前穿到顶层，整个 `build` 以"内部错误"退出 5。现在报 `ASSET/CONVERT-FAILED` 带位置、退出 1，**其它图与正文照常生成** | `uv run pytest tests/test_assets.py -k broken_image -q` |
| 最小补拉 = 只拉缺的 | `assets deps` 把待补拉的汇总成**一条**命令；`need_pull` 收两类：LFS 指针，以及缺失但 `.gitattributes` 声明走 LFS 的文件（与单条 `MISSING` 的建议一致） | `uv run docxmgr --format json -C <带指针图的项目> assets deps` |
| "文件存在"≠"是本体" | 对账读内容：按魔数判类型、按 `version https://git-lfs.github.com/spec/v1` 认指针。只看"文件在不在"的工具对指针文件会放行 | `uv run pytest tests/test_assets.py -k "sniff or lfs_pointer" -q` |
| `MISSING` 的建议不误导 | 文件不在时**只有**项目 `.gitattributes` 用 `filter=lfs` 盖到它才建议拉取，否则说"补上文件（…拉取没有用）"。两种情形各一条断言 | `uv run pytest tests/test_assets.py -k missing_hint -q` |
| 两个项目互不污染 | 两个项目各有 `assets/fig.svg`（同名、一红一蓝），交替构建两轮，各自 docx 嵌的是自己的图。**检验的是走转换缓存的 PNG 后备**——反向验证：把缓存键改成按文件名寻址，测试变红 | `uv run pytest tests/test_assets.py -k two_projects -q` |
| 不改老仓库 LFS 历史 | 本阶段不触碰任何外部仓库；核心不联网、不 clone、不读凭据；`lfs_tracked()` 只读项目自己的各级 `.gitattributes`，`git lfs pull` 只是建议、不执行 | `src/docxmgr/assets.py` 的 `lfs_tracked` |
| **有 error 时不覆盖上一次有效产物（H9）** | `build` 遇指针图：退出 1、`build/` 里的产物**字节不变**（实测 61657 B、4 张图、sha256 `2471b3188989…` 前后一致），stderr 说"未构建：有 error，产物未写出（上一次的产物保持不动）"；`--keep-going` 才写出 | `uv run docxmgr -C <项目> build`（先正常构建，再把一张图换成指针） |
| Git/LFS 示例 | 仓库根与两套样例各一份 `.gitattributes`：文本统一 LF、二进制标 `binary`、LFS 规则**注释着按需开启**；`init` 把它列为项目自有文件 | `Get-Content examples/acceptance-report/.gitattributes` |
| 格式 / fallback 策略 | SVG 原生嵌入 + PNG 后备（阶段 2 已验证）；**清单的 `embed` / `fallback` 现在真的生效**（本阶段补）：`embed="png"` 只嵌 PNG；`fallback="<asset ID>"` 用项目审过的 PNG、不自动转；字体缺失检测（本阶段新增）；SVG 安全 / 外链在预检就报 | 见 §4、§5 第 20 条 |
| 仅看 Markdown 的检查 | `--markdown-only` 不碰磁盘：`state` 一律 `unknown`、`need_pull` 为空；新人没拉 LFS 时先知道要哪些图 | `uv run docxmgr --format json -C <项目> assets deps --markdown-only` |

## 2. 交付物

| 块 | 文件 | 说明 |
|---|---|---|
| 资产对账 | `src/docxmgr/assets.py` | 清单 ↔ 磁盘 ↔ Markdown 三方对账；不构建、不联网也能跑 |
| 清单语义层 | `src/docxmgr/config/datafiles.py` | `sha256` 须 64 位十六进制；`fallback` / `derived_from` 指向的 ID 必须存在；`AssetsManifest.line_of` 记每个条目的行号 |
| 命令 | `src/docxmgr/commands/assets.py` | `assets list / check / deps`；`--markdown-only`、`--part` |
| 渲染层 | `src/docxmgr/render/assets.py`、`render/blocks.py`、`render/document.py` | `resolve_asset` 静默解析，**路径解析与对账层共用 `src_to_path`**（认 `path_base`）；尊重清单的 `embed` / `fallback`；损坏图片不再让 `build` 崩溃 |
| 测试 | `tests/test_assets.py` | 49 条；每一道守门都反向验证过 |
| 文档 | `docs/assets-and-lfs.md`、`docs/cli.md` §12、`docs/decisions/008-*.md`、`docs/open-questions.md` Q17–Q23 | 操作说明与取舍（转录带提交指纹）；CLI 参考；设计理由与 16 条开放问题的逐条处置 |

## 3. 规则库变化

157 条登记：**114 active** / 43 planned（阶段 3 结束时 155 / 105 / 50）。

| 规则 | 级别 | 何时触发 | 本阶段 |
|---|---|---|---|
| `ASSET/LFS-POINTER` | error | 文件是 LFS 指针而非本体 | 诊断重写（带 asset ID / 预期类别 / 本体大小 / 最小补拉） |
| `ASSET/MISSING` | error | 文件不存在 | 建议按 `.gitattributes` 分两种 |
| `ASSET/HASH-MISMATCH` | error | 内容与清单登记的 `sha256` 不符 | 新增（planned → active） |
| `ASSET/MEDIA-TYPE-MISMATCH` | warn | 声明类型与魔数判定不符 | 新增 |
| `ASSET/LOW-RESOLUTION` | warn | 栅格图在显示宽度下低于阈值（profile `[assets.raster] min_dpi`，默认 150）；宽度以 Markdown 的 `{width=…}` 为准 | 新增 |
| `ASSET/UNREGISTERED` | warn | Markdown 引用了没进清单的图 | 新增 |
| `ASSET/UNUSED` | info | 清单登记了但没人引用 | 新增 |
| `ASSET/NO-LICENSE` | warn | 清单条目没声明许可 | 新增 |
| `ASSET/UNKNOWN-ID` | error | `fallback` / `derived_from` 指向不存在的 ID | 新增 |
| `ASSET/SVG-FONT-MISSING` | warn | SVG 的文字依赖项目模板没有的字体 | **新登记** |
| `CFG/TEMPLATE-LFS-POINTER` | error | 基准模板是 LFS 指针而非本体（模板没拉下来） | **新登记**（收口时） |

`ASSET/REPLACED-IN-REVIEW` 仍是 planned（阶段 5 来稿回收时实现）。

## 4. SVG 文字字体检测（新）

两套样例的 `assets/sample.svg` 都有 `<text>`，`font-family="SimSun, 宋体, serif"`。在没装该字体的机器上
（Linux CI、别人的 Mac）转 PNG 后备时文字会回退成别的字体，中文可能变方块，工具却一声不响。

- **事实来源是项目模板 .docx 的 `styles.xml`**（每个样式的 `w:rFonts`）。不是 profile——profile 的 `[styles]`
  只是"角色 → 样式显示名"，里面没有字体。也不硬编码任何字体（H6）：换模板就换字体集合。
- **按整条回退链判定**：一条链在模板里一个都找不到、且不含通用族（`serif` / `sans-serif`…）才报。
  `SimSun`（英文名）不在模板，但"宋体"（中文名）在——同一个字体两个名字，只看首选会误报。
- 没有 `<text>` / `<tspan>` 的图（纯路径、文字已转轮廓）不报。
- `warn` 级：不阻止构建，但必须可见。

## 5. 本阶段实测抓到并修的缺陷

全部有回归测试；标 ★ 的做过反向验证（撤掉修复 → 对应测试变红 → 字节还原）。第 13–28 条是 2026-12-21 00:35 之后修的，其中 19（子代理 `s4-lfs-docs2` 发现）、23–27（同一子代理与 ADR 008 发现）。

**三条"假绿"（24–26）是本阶段最该记住的**：工具说没问题，产物却是坏的。它们来自 ADR 008 的开放问题——那份 ADR 在 00:35 之前就写好了，我却在它写完后整整一轮没读"开放问题"那一节。教训写进了 AGENTS §6。

| # | 缺陷 | 症状 | 修法 |
|---|---|---|---|
| 1 | `lfs_tracked` 的后缀比较写错 | `suffix == pattern`（`".png"` 对 `"*.png"`）永远不相等 → `lfs_tracked` 恒 False | `suffix == pattern[1:]` ★ |
| 2 | `MISSING` 一律建议 `git lfs pull` | 文件不在多半是漏加了，叫人拉取是误导 | 只认项目 `.gitattributes` ★ |
| 3 | `lfs_tracked` 对精确路径规则失效 | 拿绝对路径去比相对模式，永远不匹配 | 比相对项目根的路径 |
| 4 | 同一张图报两条 `LFS-POINTER` | 对账接进 lint 与 build 后，`verify --build` 两个都跑 | `project._assets_checked` 标记 ★ |
| 5 | **拆渲染层诊断时留下的洞** | 渲染层静默后，损坏的图放行到 python-docx，`UnrecognizedImageError` 穿到顶层，`build` 以**内部错误退出 5** | `_insert_image` 接住它，报 `CONVERT-FAILED` ★ |
| 6 | 清单诊断没有行号、位置是绝对路径 | `D:\code\…\assets.toml [error] …`，与 lint 其它诊断不一致 | 位置用文件名 + 第 i 个 `[[assets]]` 表头的行号 |
| 7 | 数组表里按键名找行号会张冠李戴 | 同一个 `sha256 =` 出现多次 | 按 `[[assets]]` 表头定位 |
| 8 | SVG 字体检测读到空集合 | 先从 profile 读字体——里面只有样式名，规则永远不触发 | 改读项目模板的 `styles.xml` |
| 9 | 把语言代码当字体 | 对整份 XML 扫属性，`w:lang` 里的 `w:eastAsia="zh-CN"` 被收进字体集合 | 先找 `<w:rFonts>` 标签，再只在标签内取 |
| 10 | SVG 回退链在第一个引号处截断 | `'SimHei', sans-serif` 只剩 `SimHei` → 误报 | 属性写法与 `style` 写法分开收 ★ |
| 11 | 互不污染测试检验不到缓存 | 只断言了原生 SVG（直接嵌入、不走缓存）；把缓存键改成按文件名寻址，测试**依然通过** | 把 PNG 后备纳入断言 ★ |
| 12 | `assets` 上又加了一个 `--format` | 与全局 `--format` 同名，互相覆盖 | 去掉子命令那个 |
| 13 | **H9：有 error 时 `build` 仍写出产物** | 遇指针图退出 1，却用缺图的版本覆盖了 `build/` 里的好产物 | 有 error 不写出、`docx_path=None`；`--keep-going` 才写出 ★ |
| 14 | `lfs_tracked` 不认带目录的 `.gitattributes` 模式 | `assets/gen/*.png`、`assets/**/*.png`、`big.*` 全判未跟踪，`MISSING` 说"拉取没有用" | 按 gitignore 语义编译正则 ★ |
| 15 | 同一文件多处引用，`LFS-POINTER` / `MISSING` 逐条重复 | 3 处引用 → 3 条一模一样 | 每文件报一次，"另在 N 处引用" ★ |
| 16 | `raster_min_dpi` 没被读 | 阈值是常量 150，profile 配了没用 | 读 `[assets.raster] min_dpi`，诊断写明阈值与来源 ★ |
| 17 | `deps` 的 `need_pull` 不收"缺失但在 LFS 规则里"；`9993 B` 显示成 `0.0 MB` | 与单条 `MISSING` 的建议自相矛盾；小文件显示 0 | `AssetFact.lfs_tracked` 记事实；`_human_size` 自适应单位 ★ |
| 18 | `assets check` 配置错退出 1（应 3）；`--part` 下把别的部件在用的图报成 `UNUSED`；`--part toc` 说"没有匹配到" | 退出码与别的命令不一致；用户可能据此删掉正在用的图 | 配置 error 一律 3；`--part` 下不判 UNUSED 并明说；按 id 或 role 匹配 ★ |
| 19 | **基准模板是 LFS 指针时 `lint` 崩溃**（退出 5） | `zipfile.BadZipFile` 不是 `OSError`，`project_fonts` 没接住；`build` 说"母版被替换" | 新规则 `CFG/TEMPLATE-LFS-POINTER`，带 `git lfs pull --include="templates/base.docx"` ★ |
| 20 | 清单 `embed="png"` 仍原生嵌 SVG；`fallback` 只校验不生效 | 用户以为转了 PNG 其实没有；审过的后备图没被用上 | 渲染层读清单；`fallback` 条目不报 UNUSED、文件缺失报 MISSING ★ |
| 21 | `LOW-RESOLUTION` 只认清单 `width_mm`，不认 Markdown 的 `{width=…}` | 多数人只在 Markdown 里写宽度，没登记 `width_mm` 的图完全不查 | 按引用处判，Markdown 宽度优先 ★ |
| 22 | 三个子命令的 JSON 逐字相同；`--quiet` 把 `list` / `deps` 压空；`--format github` 为空 | 脚本拿到三份一样的数据；CI 日志一片空白 | 各自成形状；结果行用 `print`；github 下退回文本 ★ |
| 23 | `lfs_tracked` 不认子目录 `.gitattributes`、不认 `-filter` | git 认嵌套与取消行，工具给出相反的建议 | 按"根 → 文件所在目录"拼接，最后一个匹配的说了算 ★ |
| 24 | **假绿 O1：`path_base="root"` 时图全丢** | 对账层按根解析、渲染层按 `.md` 目录解析——`lint` / `build` 退出 0，**DOCX 里一张图都没有**（实测 4 → 0） | 两层共用 `src_to_path` ★ |
| 25 | **假绿 O2：`x.gif` 实为 PNG** | 对账层按内容不报、渲染层按扩展名跳过，`build` 退出 0 而图丢了 | 对账层报 `UNSUPPORTED-FORMAT`，带"把扩展名改成 .png" ★ |
| 26 | **假绿 O3：含脚本的 SVG** | `lint` / `assets check` 退出 0——预检对 SVG 安全是假绿 | 判定移到对账层；渲染层只拒绝嵌入 ★ |
| 27 | 文件**所在目录**的 `.gitattributes` 从没被查（第 23 条的 off-by-one） | 用户最常放 `.gitattributes` 的位置恰好是漏掉的那层 | 循环后补查 ★ |
| 28 | 第 21 条的归因被一次改动改坏 | 加个空格的 `apply_patch` 把 `w_src` 挪出 `if`，归因永远说"清单"；断言写成 `A or B` 永远为真 | 缩回 `if`；断言改成精确匹配 ★ |

### 两次测量错误（没有据此改代码）

- **退出码取错**：`uv run docxmgr … | Select-Object -First 1` 之后读 `$LASTEXITCODE`，拿到的是管道提前终止后的值，
  一度显示 `assets` 在项目外运行退出 0。用 `subprocess` 重测：`assets` 及三个子命令在项目外**全部退出 3**，与
  `lint` / `build` 一致。没有 bug，不需要改。
- **反向验证脚本不还原状态**：第一版脚本在多步之间不恢复被撤掉的修复，四项里只有一项被真正验证，另外三项的
  "通过"是带着前一步缺陷跑出来的。重写为每项独立：改 → 测 → 字节还原并校验。

## 6. 决策留档

详见 ADR 008。要点：

- **资产事实类诊断只有一个来源**（对账层）。渲染层只静默跳过拿不到本体的图，只报转换时才知道的
  `CONVERTER-MISSING` / `CONVERT-FAILED`；SVG 安全 / 外链读字节即可判，归对账层。
- **两层对"这张图在哪"的判断必须逐字一致**——由共用 `src_to_path` 保证，而不是各写一份再小心维护。
- **对账有两个入口**（`lint`、`build_project`），因为 `build` 不跑 lint。
- **字体的事实来源是项目模板**，不是 profile，也不是硬编码表。
- **转换缓存按内容哈希寻址**（阶段 2 已做，本阶段用反向验证证明它是对的）。
- **初版不部署 LFS 服务、不改远端、不跑历史迁移、不定大小门槛。**

## 7. 已知限制（诚实标注）

仍开放的都誊入了 `docs/open-questions.md`（Q17–Q23），这里只列要紧的：

- **`privacy` 只是标注**（`public` / `internal` / `private`）：给人 / 合规看的，不影响渲染——本来就该如此。
  profile 的 `[assets.svg] policy` / `require_fallback` / `[assets] formats` 仍未被消费（Q 与 ADR 008 O8）。
- **对账层诊断固定用规则默认级别**，不走 profile / 项目决议：把 `ASSET/LOW-RESOLUTION` 设为 `off` 照报（Q17）。
  宁可多报。
- `verify._expected_fonts` 里仍有一串**硬编码的字体名**（H6 相悖），只服务 PDF 级的 `FONT-UNEXPECTED`；没动（Q19）。
- **`.gitattributes` 的模式解析**：带目录、`**`、`-filter`、嵌套目录都按 git 语义实现了；**不认**宏属性 `[attr]lfs`、
  否定行 `!path`、反斜杠转义与字符类 `[...]` 的完整语义（Q22）。
- **SVG → PNG 转换缓存的键不含转换器版本**：参数今天是常量所以正确，升级 resvg 后会命中旧缓存（Q18）。
- `ASSET/LOW-RESOLUTION` 只对 PNG / JPEG 读像素尺寸；SVG 不判。模板样式只经主题引用字体时，
  `SVG-FONT-MISSING` 因"没有依据"不判（Q20，宁可不报不猜）。
- 文本格式的 `LFS-POINTER` 建议里带一段定位用的 oid 注释；要可直接执行的干净命令用 `deps --format json` 的
  `pull_command`（Q23）。
- 没有部署任何 LFS 服务；`git lfs pull` 命令只是**建议**，核心不会执行。

## 8. 下一阶段入口

阶段 5（Word 来稿回收与版本）：`review export / import`、`versions list`，`REVIEW/*` 的 8 条规则与
`ASSET/REPLACED-IN-REVIEW` 仍为 planned。
