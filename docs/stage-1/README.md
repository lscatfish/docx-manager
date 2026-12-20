# 阶段 1：独立包与规范骨架

> 过关标准（任务书 §9）：**在没有 DigitalTwin 的目录也可安装并初始化合成项目；输入、扩展和例外清楚。**
> 完成时间：2026-12-20。tag：`stage-1`。

## 1. 过关证据

| 证据 | 结果 | 复现 |
|---|---|---|
| 独立安装 | `uv sync` 在空目录按 `uv.lock` 装齐依赖；`uv build` 出 wheel | `uv build` → `dist/*.whl` |
| 可装命令行 | `uv run docxmgr --help` 列出 11 个命令 | 见 `docs/cli.md` |
| 无 DigitalTwin 可初始化 | `uv run docxmgr init <dir> --title …` 生成 zh/en 两套合成项目；`examples/` 下就是两个实例，均 **0 error** 加载 | `uv run docxmgr -C examples/acceptance-report template check` |
| 项目不认识具体工程 | `src/docxmgr` 源码 grep 不到 `DigitalTwin`/`Materials`/比赛名/人名 | `rg -n "DigitalTwin\|Materials/" src/` → 0 |
| 输入清楚 | `document.toml`（清单）、`assets.toml`、`references.toml`、Markdown（`docs/markdown-spec.md`）、`template.toml`（模板规格） | 五份 schema：`uv run docxmgr schema export` |
| 扩展清楚 | profile `extends` 继承；项目 `[overrides.rules]`/`[roles]`/`[overrides.terms]`；`rules explain` 显示每条规则来自哪一层 | `uv run docxmgr -C examples/sensor-calibration rules explain TEXT/QUOTE-STRAIGHT` → `off`，来源 `profile:<builtin>` |
| 例外清楚 | 保护类规则（`min_level` ≥ warn）不可关闭，覆盖即报 `CFG/RULE-LEVEL-LOCKED`；项目 `ignore` 排除非正文文件 | `tests/test_cli_and_project.py::test_project_rule_level_lock_is_reported` |
| 两套模板配法 | `zh-base`（A4/宋体黑体/TNR/固定 20 磅）与 `en-base`（Letter/Calibri）同一包、同一 CLI、只换配置 | `examples/*/templates/base.toml` |
| 测试 | `pytest -q`：**43 passed**；`ruff check`/`format --check` 干净 | — |

## 2. 交付物清单

| 类别 | 文件 |
|---|---|
| 包与版本 | `pyproject.toml`（`docx-manager 0.1.0`，`requires-python >= 3.14`，`uv_build`），`src/docxmgr/` |
| CLI 用法 | `docs/cli.md` |
| schema | `MANIFEST_SCHEMA`/`PROFILE_SCHEMA`/`ASSETS_SCHEMA`/`REFERENCES_SCHEMA`/`TEMPLATE_SCHEMA`，`schema export` 导出 JSON Schema |
| 规范登记与写作手册 | `docs/rule-registry.md`、`docs/markdown-spec.md`、`docs/authoring-guide.md`、`docs/error-codes.md` |
| 两套样稿/模板 | `examples/acceptance-report/`（zh，9 个部件：封面/摘要/目录/3 章/参考文献/2 附录）、`examples/sensor-calibration/`（en，4 个部件：目录/2 章/1 附录——**证明角色可缺省**） |
| 基线 profile | `zh-technical-report`、`en-technical-report`（`src/docxmgr/data/profiles/`） |
| 合成基准模板 | `src/docxmgr/data/templates/{zh-base,en-base}.toml` → `init` 时生成为 `templates/base.docx` 并把 sha256 写进清单 |
| 项目骨架 | `src/docxmgr/data/scaffold/{zh,en}/` |
| 有效/无效 fixture | `tests/fixtures/md/valid/full-syntax.md`、`invalid/*.md`（28 个，文件名 = 期望规则）、`legacy/`（合成旧拼法） |
| 测试与运行结果 | `tests/`（43 用例）；CI：`.github/workflows/ci.yml`（普通 CI + Word 渲染 CI 分开） |
| 可核对的示例 DOCX | **阶段 2** 交付（本阶段只有模板 `base.docx`，没有正文产物） |
| 渲染 QA / 未测试项 | 模板样式经 Word 渲染核对（work-log 19:40）；正文构建、PDF 级验收为阶段 2/3，**本阶段未测** |

## 3. 模块一览

```
src/docxmgr/
├─ cli.py, commands/        CLI（argparse）：init profile rules template schema 已实现；lint build verify assets review versions 占位
├─ exitcodes.py             退出码 0–5
├─ diagnostics.py           Diagnostic / Collector / text·json·github 输出
├─ rules.py, rules_builtin.py   规则注册表（138 条，14 active）+ core←profile←project 级别决议
├─ config/                  schema.py（声明式 TOML 校验 + JSON Schema 导出）、manifest.py、profile.py、datafiles.py、toml_io.py
├─ project.py               load_project()：清单 → profile → 角色合并 → 规则决议 → 模板哈希
├─ template/                spec.py（template.toml schema）、build.py（→ .docx）、measure.py（测参考文档）
└─ data/                    profiles/、templates/、scaffold/
```

## 4. 本阶段发现并修正的问题

见 `docs/work-log.md` 2026-12-20 19:40 节：规则级别判断方向、profile 缺键、TOML 顶层键位置、浮点字号崩溃、python-docx 内置样式主题色残留、Header 制表位冲突、`references.toml` 的 `year` 应允许整数。

## 5. 留给后续阶段的接口

- 阶段 2：`commands/build.py` 实现 `Markdown → 中立模型 → DOCX`；`document.toml` 的 `[[parts]]`/`roles` 已就绪；`xref`/`numbering`/`styles` 配置已被 profile 定义。
- 阶段 3：`commands/lint.py`/`verify.py` 消费 `tests/fixtures/md/invalid/*`（文件名即期望规则）与 `rules_builtin.STATUS`（planned → active）。
- 阶段 4：`assets.toml` 字段已定义（id/path/sha256/embed/fallback/license/source/privacy/derived_from/transform）。
- 阶段 5：`roles` 支持任意自定义角色（如"心得体会"）且 `verbatim = true`。
