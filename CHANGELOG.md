# 变更日志

本文件记录 `docx-manager` 每个阶段的用户可见变更。格式参照 Keep a Changelog；版本号按语义化版本。
硬约束与工作流程见 `AGENTS.md`；每个阶段的证据见 `docs/stage-N/README.md`。

## [未发布]

### 变更

- **Python 下限放宽到 3.11**（原为 3.14）：3.12 / 3.13 的环境现在能直接用本仓库。`.python-version` 仍是 3.14（开发版本）。
  代码里 6 处 3.14 才合法的 `except A, B:` 加回了括号，ruff 的 `target-version` 同步改成 `py311`（否则会被再改回去）。
- **非 Windows 上可以导入，没有公式的文档可以构建**。以前 `render/math.py` 在模块顶层 `import winreg`，Linux 上
  `import docxmgr.cli` 直接失败；现在 `winreg` 只在 Windows 上、在 `find_xsl()` 里延迟导入。
- **公式后端惰性化**：只有文档里真有公式才去找 Office 自带的 `MML2OMML.XSL`。没有公式的文档在没装 Office 的机器上
  照样能构建；有公式而找不到 XSL 时每个公式报一条带位置的 `MATH/NO-BACKEND`，另有一条环境级的写明怎么修
  （这条路径依赖 Office 的 `MML2OMML.XSL`；设 `DOCXMGR_MML2OMML_XSL` 指向它）。`MathConverter` 构造时不再读盘、不再失败。
- **持续集成**（`.github/workflows/ci.yml`）：矩阵 ubuntu-latest × Python 3.11 / 3.14 + windows-latest × 3.14；
  `uv sync --locked`；`uv run pytest`（日志里有"N passed / skipped"汇总行与 skip 名单）。Word 渲染 job 默认不跑，
  仓库变量 `WORD_RENDER_RUNNER` 指向装了 Word 的 self-hosted runner 后才跑（`docs/open-questions.md` Q36）。

### 修复

- **`docxmgr init` 的示例摘要不再带 `{{title}}`**：骨架的 `front/abstract.md` 不是 `.tmpl`，init 不替换，占位符原样进了 DOCX。
  现在示例句里不放占位符（原因见 Q37），并有一条回归测试扫描生成的全部文本文件与 DOCX 正文。
- `docs/stage-6/tools/second_project.py`：f-string 表达式里的反斜杠（3.12+ 语法）移出；REF 域计数的正则 `\\bREF\\b` 匹配的
  其实是"字面反斜杠 + b"，改成词边界 `\bREF\b`。归档的 `second-project.md` 里"REF 域 0"因此是假 0——转录没有手改，
  等在 main 上重跑生成器后核对。

### 测试在没有 Office 的环境里怎么跑

公式转换依赖桌面版 Office 自带的 `MML2OMML.XSL`（许可原因不随仓库分发）。GitHub 托管 runner、Linux、没装 Office 的
开发机都没有它：

- `tests/conftest.py` 只在找不到 XSL 时把公式转换换成固定桩，并在 pytest 报告头明示"公式后端：桩"。
  装了 Office 的机器上什么都不替换，全部走真实 XSLT（有一条测试专门核对这一点）。
- 新增 `office` 标记：桩管不到的用例（在子进程里跑真实 CLI）在缺 Office 时 skip，`-ra` 把名单和原因打进日志。
  skip 是"未验证"，不是通过。

### 数字（2026-12-21 实测）

整套测试逐版本实跑（各版本独立 venv：`UV_PROJECT_ENVIRONMENT=.venv3XX` + `uv sync --python X` + `uv run --python X pytest`；
汇总行与 junit 交叉核对）：

| Python | Windows 本机（装了 Office） | Linux（WSL Ubuntu-22.04，没有 Office） |
|---|---|---|
| 3.11 | 289 passed, 4 deselected | 287 passed, 2 skipped, 4 deselected |
| 3.12 | 289 passed, 4 deselected | — |
| 3.13 | 289 passed, 4 deselected | — |
| 3.14 | 289 passed, 4 deselected | 287 passed, 2 skipped, 4 deselected |

- Linux 上的 2 条 skip 就是 `office` 标记的那两条（真实转换器的核对、子进程里跑真实 CLI）。
- 托管 runner 模拟（Windows 本机，把 Office / Word / LibreOffice 藏起来）：287 passed, 2 skipped, 4 deselected。
- 改动前基线：四个版本都是 283 passed, 4 deselected；把本机 Office 藏起来则 61 failed, 222 passed——托管 runner 上
  会是同样的结果（云端 ubuntu 那条腿则更早，死在 `import winreg`）。
- 依赖集合在 3.11–3.14 上完全相同（Windows 29 个包，Linux 27 个；差的两个是 Windows 专属的 pywin32、colorama），都有 wheel。
- 下限不再往下：代码用了 `enum.StrEnum` / `tomllib`（3.11 才有），3.10 已 EOL。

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
