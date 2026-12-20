# 变更日志

本文件记录 `docx-manager` 每个阶段的用户可见变更。格式参照 Keep a Changelog；版本号按语义化版本。
硬约束与工作流程见 `AGENTS.md`；每个阶段的证据见 `docs/stage-N/README.md`。

## [0.2.0] - 2026-12-21（阶段 6：真实项目试点与推广）

阶段 6 用一份真实的 5 章比赛报告做试点，用眼睛看渲染出来的 PDF，暴露并修掉了一批"数字上看不出来"的问题。
同时用户加了三条硬约束：**禁止降采样**（H14）、版本占用走 git tag、**库与 example 分开、库可独立迁移**（H15）。

### 新增

- **`assets.path_base = "assets"`**：图片路径相对 `assets.root` 登记的资源目录。图集中放一个目录、Markdown 里写相对它的路径——真实项目最自然的约定，以前做不到。
- **页眉占位 `{{chapter}}`**：替换成该部件第一个一级标题的文字。`{{part}}` 不再退到部件 id。页眉页脚按 Word 的链接语义处理（各节默认共享；替换结果不同才断链，页脚的页码域因此保留）。
- **封面字段带标签**（profile `[cover].fields[].label`）与**字符串列表值**（`[meta]`）："作品名称：… / 参赛队员：…（两行）"这种固定封面。
- **图组并排布局**：无边框表格、每行 `per_row` 张；布局表格打 `w:tblCaption="docxmgr:figure-group"` 标记，`verify` 据此不当成内容表格检查。以前每行一张图上下排。
- **`BUILD/PDF-FAILED`**（规则，error）：`--pdf` 没出 PDF 时带后端给的原因；缺可选依赖时直接说装哪个（`docx-manager[word]`）。
- 库可独立迁移的实证测试：全新 venv 只装 wheel[svg] → `init`/`lint`/`build`；wheel 只含 `docxmgr/`（`examples/`、`docs/`、`tests/`、`private/` 一律不进）。

### 修复

- **SVG 根元素带物理单位**（Inkscape 导出 `width="168mm"`）：resvg 报 "invalid size"，传 `width=` 也救不了。现在先按 px/mm/cm/in/pt/viewBox 算固有尺寸、归一化根标签再转；PNG 后备按 `raster_min_dpi`（渲染层以前不读这个键）；缓存键含 dpi。
- **图表题注的书签只包编号**：以前包整段，正文 `[@fig:x]（a）中` 被 REF 域回显成 `图1.2 某某整机模型与原型实物（a）中`——题注文字混进正文。
- **页眉每节都是目录那节的 `toc`**：`{{part}}` 被替换成部件 id，且 python-docx 新节默认链接上一节，第一节替换完占位符就没了。
- **`TEXT/DASH` 误报**：一字线作范围号（2012—2023 年）、连接号（比例—积分）、表格里表示"无"（GB/T 15834—2011 / GB/T 1.1）都是合法的；以前全报成破折号且标 fixable——`--fix` 会写坏稿子。现在范围号 / 表格"无"不报，紧贴文字的降为 warn，有停顿的才是 error。
- **`-C` 下的相对路径**：`verify --docx`、`build -o`、`template build` 的 `spec` / `-o` 以前按当前目录解析，和 `lint` / `build` 的源稿不是一个基准。现在统一按 `-C` 的目录解析。
- 库代码与提示文本不再假设仓库布局（`uv sync --extra` → `docx-manager[extra]`；`templates/base.toml` → 清单 `template.spec`）。

### 不做

- **不降采样**：任何图不缩放 / 不重编码 / 不压缩 / 不转格式，嵌入时原字节照搬（H14，用户明示）。
- **版本占用不加去重 / 归档 / 外链逻辑**：git 管理后历史版本按需合成、tag 标版本（Q28 已自决）。

### 数字

- 测试 260 → **283 passed**（+4 word）；规则 158：**121 active** / 37 planned。
- 试点：5 章 Markdown → DOCX 46 MB（80 图、214 公式、178 REF 域、34 表 + 9 图组）→ Word 渲染 **74 页 PDF**；`verify --levels docx,pdf --require pdf:word` rc=0。与旧交付稿对照：REF 域 0 → 178、直接格式 1679 → 0。
- 剩 12 个 error 全是要作者判断的内容问题（表格里放截图 10、原稿重复表号 1、引用了已判定删除的文献 1）——见 `docs/stage-6/README.md` §5。

## [0.1.0] - 2026-12-20（阶段 0–5）

阶段 0 勘察、阶段 1 受限 Markdown 与 lint、阶段 2 DOCX 渲染、阶段 3 verify 三级验收、阶段 4 资产清单、
阶段 5 审阅稿导出与来稿回收。详见各阶段报告与 `git log`。
