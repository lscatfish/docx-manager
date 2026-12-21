# docx-manager · 论文写作库

新稿采用 Quarto 和 Pandoc Markdown。人和 AI 共同维护章节、素材、引用与样式，Git 审阅源文件，Quarto 生成 Word。

1. 先读 [edit.md](edit.md)，按任务选写法和对照图。
2. 打开 [七组源码与成品对照](templates/format/gallery.html) 或 [Markdown 样式表](templates/format/README.md)，复制 [论文源稿](templates/writing/paper.qmd) 或 [多章骨架](templates/writing/book/README.md)，搭配 [语言模板](templates/language/README.md) 写作。
3. 支持仓库技能的客户端可调用 [quarto-paper](.agents/skills/quarto-paper/SKILL.md)。其他编辑器直接读 edit.md 即可。
4. 需要封面、罗马页码、自动目录和随章变化的页眉时，按 [Word 交付步骤](edit.md#word-交付) 生成 DOCX 和 PDF。可查看[目录样张](templates/format/preview/word-report-3.png)。

以下保留早期 Python 工具的使用说明，供旧稿复现。新模板不依赖该工具。

## 旧版 docxmgr

> **Markdown 为唯一主稿的 Word 报告管理器。** 多人 + AI 协作写技术报告：受限 Markdown 进 Git 审核合并 → 构建成样式稳定的 DOCX/PDF → 队友用 Word 审阅 → 三方核对回收成候选补丁，人批准后合回 Markdown。
>
> 状态：**阶段 0–6 全部完成**：`lint`/`build`/`verify`/`assets`/`review` 已实现；真实 5 章报告（74 页）与第二项目（全新环境只装 wheel）都跑通。tag `stage-0`、`stage-2`…`stage-6`。库可独立迁移（wheel 只含 `docxmgr/`）。

- [写作指南（一页）](docs/authoring-guide.md) · [受限 Markdown 规格](docs/markdown-spec.md) · [错误编号表](docs/error-codes.md) · [CLI 参考](docs/cli.md)
- 设计决策：[ADR 列表](docs/decisions/) · 规范登记：[rule-registry](docs/rule-registry.md) · 资源与 LFS：[assets-and-lfs](docs/assets-and-lfs.md)
- 阶段报告：[阶段 0 勘察](docs/stage-0/README.md) · [阶段 1](docs/stage-1/README.md) · [阶段 2](docs/stage-2/README.md) · [阶段 3](docs/stage-3/README.md) · [阶段 4](docs/stage-4/README.md) · [阶段 5](docs/stage-5/README.md) · [阶段 6 试点与推广](docs/stage-6/README.md)
- 代理操作手册（硬约束与工作流）：[AGENTS.md](AGENTS.md) · [工作日志](docs/work-log.md)

## 安装（拉仓库 + uv，Python ≥ 3.11）

```bash
git clone https://github.com/lscatfish/docx-manager.git
cd docx-manager
uv sync                 # 建环境（含 pytest/ruff）；本机没有仓库指定的 Python 3.14 时 uv 会自己下载
```

- 不发 PyPI 包，这是唯一的安装方式：拉下仓库、`uv sync`，下面的命令都通过 `uv run docxmgr …` 运行（私有仓库，需要访问权限）。
- **Python ≥ 3.11**（3.11 / 3.12 / 3.13 / 3.14 逐版本实测全绿）。仓库用 `.python-version` 固定开发版本 3.14；
  要在别的版本里用（例如把本仓库当路径依赖放进 3.12 的环境），`uv sync --python 3.12` 即可。
- 公式转换依赖桌面版 Microsoft Office 自带的 `MML2OMML.XSL`（不随仓库分发）：没有它的机器上，
  **没有公式的文档照常构建**；有公式会报带位置的 `MATH/NO-BACKEND`，按提示设置 `DOCXMGR_MML2OMML_XSL`。

## 5 分钟上手

```bash
uv run docxmgr init my-report --title "设备验收报告"   # 或 --language en
cd my-report
uv run docxmgr lint            # 源稿检查（只报告，不改字）          —— 已实现
uv run docxmgr build --pdf     # Markdown → build/<id>.docx + PDF   —— 已实现
uv run docxmgr verify --levels source,docx,pdf --backend word   # 三级验收 —— 已实现
uv run docxmgr assets deps        # 图片依赖清单；LFS 本体没拉下来时给出只拉缺的那条命令 —— 已实现
uv run docxmgr review export      # 登记审阅基线；import 归档来稿、compare 三方比较、apply 只应用批准的候选 —— 已实现
```

正文只写受限 Markdown：标题带稳定 ID、图题写在 `![这里](路径)`、表题写在表格下一行 `: 这里`、公式 `$$…$$ {#eq:id}`、引用 `[@fig:id]` / `[@T1]`。编号全部自动生成，正文里不写显示号。

## 三层

```
通用核心 docxmgr（本包，零项目知识）
   ▲ profile（声明式 TOML，可换可锁版本）：角色、编号模式、样式映射、版式、规则级别、术语
   ▲ 项目实例：document.toml + assets.toml + references.toml + Markdown + 资源 + 基准模板
```

`examples/acceptance-report`（中文，9 部件）与 `examples/sensor-calibration`（英文，4 部件，无封面/摘要/参考文献）用同一个包、只换配置运行——证明核心不认识任何具体项目。

## 开发

```bash
uv run pytest             # 289 passed（另 4 条需要 Word，默认 deselected）
uv run ruff check . && uv run ruff format --check .
```

- 用 `uv run pytest`，不要再加 `-q`：`pyproject.toml` 的 addopts 已经是 `-q -ra`，叠成 `-qq` 就不打印"N passed"汇总行和 skip 名单了。
- 测试与 Office：`tests/conftest.py` 只在本机找不到 `MML2OMML.XSL` 时把公式转换换成桩（报告头会写"公式后端：桩"）；
  `office` 标记的用例（在子进程里跑真实 CLI）在这类环境 skip。装了 Office 的机器上全部走真实转换。
- 另有 4 个 `word` 标记的真实渲染测试需桌面版 Word（`uv run pytest -m word`），默认不跑。
- 持续集成：`.github/workflows/ci.yml`（ubuntu × Python 3.11 / 3.14 + windows × 3.14）。GitHub 托管 runner 上没有 Office / Word，
  所以那里是"桩 + skip"；真实公式转换与 Word 版面要在装了 Office 的机器上验证（见 `docs/open-questions.md` Q36）。
- 许可证：暂为私有（见 `docs/open-questions.md` Q08）。
- 本仓库不含任何比赛/队伍/私有工程内容；`docs/stage-0/` 的勘察档案公开发布前需脱敏。
