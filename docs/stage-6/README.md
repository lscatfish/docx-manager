# 阶段 6：DigitalTwin 试点与推广 —— 过关报告

> 仅本地留档，公开发布前需脱敏（含项目名称、队员、学校等比赛信息）。
> 任务树：tree-01e0482b3c731920；本阶段 2026-12-21 04:00–05:40。上一阶段见 `docs/stage-5/README.md`。

## TL;DR

- **一份真实的 5 章比赛报告（1758 行 Markdown、86 张图、7 条文献）用 `docxmgr` 从 Markdown 跑到了 Word 真实渲染的 74 页 PDF**，产物级 `verify --levels docx,pdf --require pdf:word` **rc=0**。
- 剩下 **12 个 error 全是内容层、要作者判断的**（表格里放截图 10、原稿重复表号 1、引用了已判定删除的文献 1）——工具能机械做的到此为止，**没有一项是替作者拍板的**。
- 试点暴露并修掉 **9 个库侧缺口**（都在 main，测试 260 → 275）：`path_base="assets"`、SVG 物理单位、页眉链接语义、`{{chapter}}`、题注书签只包编号、图组并排 + 布局表格标记、封面带标签字段、`-C` 相对路径、库可独立迁移的实证。
- 用户在本阶段加了三条硬约束（H14 禁止降采样 / 版本占用走 git tag / H15 库与 example 分开），已入 AGENTS。

## 1. 试点的边界

| | 做法 |
|---|---|
| 源 | `D:\code\DigitalTwin\Materials\{正文,图片,参考文献清单.md,官方通知}`，**只读**（H2） |
| 副本 | `private/digitaltwin/`（`.gitignore` 忽略，**不入库不入包**），独立 git 仓库：`9277423` 原样快照 → `5e4dfdd` 迁移后。用户 04:0x 指示"复制好一个版本，不要追活的源" |
| 为什么固定副本 | 勘察期间源目录仍在被改（03:37 三章变动）；DigitalTwin 的 `Materials/正文` 不在它自己的 git 里 |
| 原稿是否动过 | **没有**。每次实验后核 `mtime` + 字节数；实验产物只在 `.scratch/` |

## 2. 旧方言 → 受限 Markdown（确定性迁移，lint 驱动）

脚本 `private/digitaltwin/tools/migrate_legacy.py`（一次性，不进核心；规格见 `docs/markdown-spec.md`）。改了四轮，每轮由 lint 的诊断指出规则缺口：

| 旧写法（实测） | 新写法 | 数量 |
|---|---|---|
| `# 1 绪论` / `## 1.1 x` | `# 绪论 {#sec:ch1}` / `## x {#sec:ch1-1}` | 85 |
| `![alt](p)` / 空行 / `^ 图1.1 题注` | `![题注](p){#fig:1-1}`（题注并入 alt；显示号由工具生成） | 58 |
| 两张图紧挨或隔空行 + 一个 `^ 图x.y 总题（a）…（b）…` | 图组：`![（a）…](p)` / `![（b）…](p)` / `: 总题 {#fig:x-y}` | 2 |
| **无表头表格做田字格布局**（`| ![](a) \| ![](b) |` + 下一行子图题） | 图组（同上）——旧构建器用表格排图组 | 7 |
| `^^ 表1.1 题注` 在表格**上方** | `: 题注 {#tab:1-1}` 在表格**下方**（本项目规格） | 34 |
| `![[path]]`（Obsidian 嵌入，路径带 `图片/` 前缀） | `![…](path)` | 15 |
| `$$ … \tag{3.1} $$` | `$$ … $$ {#eq:3-1}` | 40 |
| 正文 `图1.1` / `表1.1` / `式(3.1)` / `第3.5节` | `[@fig:1-1]` / `[@tab:1-1]` / `[@eq:3-1]` / `[@sec:ch3-5]` | 178 |
| `[S1]` / `[S1-2，S1-3]` | `[@S1]` / `[@S1-2; @S1-3]` | 3 |
| `**（1）振动筛**` 独立一行（旧方言的四级标题） | `#### 振动筛 {#sec:ch2-2-1-1}` | 9 |

`tools/migrate_bib.py`：`参考文献清单.md`（GB/T 7714 著录串表格）→ `references.toml` 分字段，只解析正文实际引用的 7 条（`[J]` 期刊 / `[P]` 专利）；解析不了的（S4）原样跳过让 lint 报。

`assets.toml`：登记 86 张被引用的图（`path` 相对项目根；ID = ASCII 文件名词 + 路径哈希前 8 位——按文件名生成会撞，中文文件名只剩 `_`；`sha256` 实算；`source` / `license` 是占位，需项目方补）。

## 3. 产物与验收

```
uv run docxmgr -C private/digitaltwin build --keep-going --pdf --backend word
uv run docxmgr -C private/digitaltwin verify --levels docx,pdf --require pdf:word
```

- `--keep-going`：有 error 仍写出产物（H9 的例外通道，默认不开）——为了看结构。
- DOCX 46.0 MB：80 张图（18 张 SVG 原生嵌入 + PNG 后备）、**214 个 OMML 公式**、**178 个 REF 域**、235 个书签、34 张内容表 + 9 张图组、TOC 域。
- Word COM 真实渲染 → **74 页 PDF**；`verify` docx + pdf 两级 rc=0，产物级只剩 2 条 info（TOC 域需 F9 刷新 / 页数）。
- `build/dt-report.build.json` 记录渲染事实（后端 word、页数、docx/pdf sha256、各段耗时）——verify 只信它，用户传的 `--backend` 只是意图。

### 与旧构建器交付稿（v113）对照

| 指标 | 旧 v113 | docxmgr | 解释 |
|---|---|---|---|
| REF 域 | **0** | **178** | 旧稿的交叉引用全是手写字（改稿即错）；新稿全是域，F9 自动更新 |
| 直接格式（rPr 带 color/rFonts） | **1679** | **0** | 旧稿样式漂移的根源（每处 `sz=24` 等直接格式）；新稿零直接格式，全部走样式 |
| 书签 | 97 | 235 | |
| 页数 | 105 | 74 | 旧稿正文 12pt 直接格式；新稿 10.5pt（比赛模板实测值，`survey-template.md` §3）。**新稿更符合模板** |
| 表格 | 59（内容 45 + 布局 14） | 43（内容 34 + 布局 9） | 源稿实有 34 张内容表，新稿一张不少；旧稿多出的 11 张是旧构建器自己包的（子图 / 截图） |
| 图 | 122 | 102 | 旧稿同一张图多处引用各嵌一份；新稿按内容去重 + SVG 后备 |
| 大小 | 37.8 MB | 46.0 MB | 新稿 SVG 的 PNG 后备按 `raster_min_dpi=300` 出图（旧构建器固定 1600px），更清晰也更大。**H14 禁止降采样，这是预期行为** |
| 页眉 | 每节手写（含硬编码页码 "20""21""43""44"） | `{{chapter}}` 按节替换，页码是 PAGE 域 | 旧稿 footer5–9 是**硬编码的纯文本页码**（`survey-template.md` §5） |
| 参考文献编号 | 手写 | 顺序编码制，按首次引用自动编号 | |

## 4. 用眼睛看 PDF 才发现的问题（数字上看不出来）

全部已修，每条都有测试：

| 现象 | 根因 | 修法 | 提交 |
|---|---|---|---|
| 每页页眉右上角都是 `toc` | `{{part}}` 被替换成 part.id；python-docx 新节默认链接上一节，第一节替换完占位符就没了 | 按 Word 链接语义：默认共享，替换结果不同才断链并深拷贝模板原始页眉（快照放 ctx）；不退到部件 id | `effe0bc` |
| 页眉 STYLEREF 域全页报"应用 Heading 1" | 中文 Word 的内置样式显示名是"标题 1"，域代码里的样式名要和运行时本地化名一致——三种写法实测全报错 | 不用 STYLEREF；新增 `{{chapter}}` = 部件第一个一级标题文字，每章开新节即可 | `effe0bc` |
| 正文 `图1.2 某某整机模型与原型实物（a）中` | 题注书签包整段，REF 域回显整段 | 书签只包编号 run（公式早就是这样）；第一版测试经 REF 域断言直接绿——样例没有 `[@fig]` 引用，改成直接断言书签范围 | `4cd7e7e` |
| 图组两张子图上下排 | 注释写着"并排布局阶段 2 后期用表格实现"一直没做 | 无边框表格并排（`per_row`），`w:tblCaption="docxmgr:figure-group"` 打标记，verify 据此跳过三线表 / 表题检查 | `4cd7e7e` |
| 7 张 SVG 转 PNG 失败 "invalid size" | Inkscape 导出 `width="168mm"`，resvg 不认物理单位，传 `width=` 也救不了 | `svg_intrinsic_px()`（px/mm/cm/in/pt → viewBox）+ 归一化根标签；后备按固有像素 × `raster_min_dpi`（渲染层以前不读这个键）；缓存键加 dpi | `0e28a91` |
| 9 段加粗编号行是直接格式 | 旧方言的四级标题 | 迁移成 `####`；lint `DIRECT-FORMAT` 9 → 0 | 副本 `a78fc4e` |
| 封面标题折两行 | 内置基线 26pt；比赛模板 22pt | 试点 `templates/base.toml` 按实测值覆盖（正文 10.5 / 二级 14pt 楷体 / 封面 22pt） | 副本 `5e4dfdd` |

## 5. 剩下的 12 个 error —— 要作者判断，工具不替人拍板

| 规则 | 数 | 位置 / 内容 | 建议 |
|---|---|---|---|
| `MD/INLINE-IMAGE` + `STRUCT/IMAGE-IN-TABLE` | 10 | 第 1 章第 79 行"软硬件平台及其用途"表第三列"略览"放了 10 张软件截图 | **唯一一张真表格带图**。规格禁止表格放图。两个方向：① 表保留两列，10 张截图改成图组（子图题 = 软件名）；② 删去"略览"列。要作者定 |
| `STRUCT/DUP-ID` | 1 | 第 4 章原稿有**两个"表 4.3"**（第 82、96 行） | 原稿真缺陷：其中一个编号写错。要作者核 |
| `BIB/UNKNOWN-KEY` | 1 | `[@S4]`——参考文献清单里 S4 标注"与 T1 同一篇，**删 S4 保留 T1**"，但正文第 1 章仍引用 | 原稿真问题：引用改成 `[@T1]`（需在 `references.toml` 补 T1）。要作者定 |

lint 另报（非阻断，列给作者）：`TEXT/DASH` 6（`2012—2023` 范围号被判破折号——**疑似规则误报**，待查）、`STRUCT/TABLE-COLUMN-COUNT` 5（表格行列数不一致，解析器会静默截断）、`MATH/TAG-NOT-ALLOWED` 5（多行 `$$ … \tag{} $$` 块，迁移只处理了单行）、`ASSET/SVG-FONT-MISSING` 7、`ASSET/SVG-EXTERNAL` 5（SVG 引了外部字体 / 文件，旧构建器同样会遇到）、`ASSET/UNUSED` 24（表格里那 30 张截图没成为 Figure）。

## 6. 库侧改动（都在 main；库与 example 分开，H15）

| 提交 | 内容 | 为什么是通用的 |
|---|---|---|
| `931d14b` | `path_base = "assets"`（图片路径相对 `assets.root`） | 图集中放一个目录、Markdown 里写相对它的路径——真实项目最自然的约定，以前做不到 |
| `931d14b` | 可迁移性实证：全新 venv 只装 wheel[svg] → init/lint/build；wheel 只含 `docxmgr/` | 用户："库是可以迁移的" |
| `0e28a91` | SVG 物理单位 / 固有尺寸 / `raster_min_dpi` 接通 / 缓存键含 dpi | 任何 Inkscape / Visio 导出的 SVG |
| `effe0bc` | 页眉链接语义 + `{{chapter}}` | 任何多章报告 |
| `58a3ccd` | 封面字段带标签 + 字符串列表值 | 任何有固定封面的报告 |
| `4cd7e7e` | 题注书签只包编号；图组并排 + 布局表格标记 | 任何有图组 / 交叉引用的报告 |
| `7a28584` | `-C` 下相对路径统一按项目目录解析 | 库不假设 cwd |

测试 260 → **275 passed**（+15）+ 4 word。

## 7. 三条新硬约束（用户 2026-12-21 04:10–04:26）

- **H14 禁止降采样**：任何图不缩放/不重编码/不压缩/不转格式。我曾提议按显示尺寸降到 ≤300 dpi 并做了实验（省 30%），用户否决；实验脚本、产物、未跑的测试全删，原稿未动。
- **版本占用走 git**：采用 git 管理后历史版本按需合成、提交用 tag 标版本，**工具不加任何去重 / 归档 / 外链逻辑**（Q28 已自决）。实测留档：88 份交付稿 2.70 GB 里 97% 是同一批图重复装载。
- **H15 库与 example 分开、库可独立迁移**：wheel 只含 `docxmgr/`；库代码与提示文本不假设仓库布局。

## 8. 开放问题

- `TEXT/DASH` 对 `2012—2023` 范围号是否误报——查规则；若是误报修核心并补测试。
- 多行 `$$ … \tag{} $$` 块的迁移（5 处）——迁移脚本补一条规则。
- `STRUCT/TABLE-COLUMN-COUNT` 5 处——源稿表格行列数不一致，要作者核。
- 比赛模板参数只覆盖了有实测依据的 3 项（正文字号 / 二级标题 / 封面标题）；`survey-template.md` 还有页眉位置、表头行高、公式字号等未覆盖——用到再补。
- 第二项目实跑（`s6-second`）：可迁移性已由 `tests/test_migratability.py` 机械化证明；实跑转录待补。

## 9. 复现

```powershell
# 库侧
uv run pytest -q                                        # 275 passed
uv build && uv run docxmgr --version
# 试点（private/ 不入库；从 DigitalTwin 只读复制后）
uv run docxmgr -C private/digitaltwin lint
uv run docxmgr -C private/digitaltwin build --keep-going --pdf --backend word
uv run docxmgr -C private/digitaltwin verify --levels docx,pdf --require pdf:word
```
