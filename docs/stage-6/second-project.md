# 阶段 6：第二项目回归（同一 wheel、全新环境、无硬编码）

> 由 `docs/stage-6/tools/second_project.py` 实跑生成，不要手改。仅本地留档。

主仓库 HEAD：`fa88aab`（跑前跑后一致）。wheel `docx_manager-0.1.0-py3-none-any.whl`，105 条目，顶层：`docx_manager-0.1.0.dist-info`, `docxmgr`。

| 步骤 | 命令 | 退出码 | 耗时 | 输出（末行） |
|---|---|---|---|---|
| 构建 wheel | `uv build --wheel --out-dir <tmp>` | 0 | 0.1s | `` |
| 建 venv | `uv venv <tmp>/venv` | 0 | 0.1s | `` |
| 只装 wheel（带 svg/pdf/word 可选依赖） | `uv pip install <wheel>[svg,pdf,word]` | 0 | 4.8s | `` |
| 版本 | `docxmgr --version` | 0 | 1.0s | `docx-manager 0.1.0` |
| init（英文骨架，全新目录） | `docxmgr init --title … --language en <tmp>/second-report` | 0 | 0.8s | `已初始化项目 second-report → %TEMP%\AppData\Local\Temp\docxmgr-2nd-u8e3koge\second-repor` |
| lint | `docxmgr -C second-report lint` | 0 | 0.3s | `0 error, 0 warn, 0 info` |
| build + PDF（Word 后端） | `docxmgr -C second-report build --pdf --backend word` | 0 | 4.2s | `已生成 %TEMP%\AppData\Local\Temp\docxmgr-2nd-u8e3koge\second-report\build\second-repo` |
| verify docx+pdf | `docxmgr -C second-report verify --levels docx,pdf --require pdf:word` | 0 | 0.5s | `  - source 级（未要求）` |

产物：DOCX 48 KB，PDF 283 KB，Word 渲染 **5 页**；公式 3，图 2，REF 域 0。
环境里没有仓库：`src/`、`examples/`、`.git` 都不存在；`PYTHONPATH` 清空。库与 example 分开、库可独立迁移（H15）。
