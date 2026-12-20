# 待确认问题与保守选择

> 用户离开期间不提问（H10）。拿不准的事记在这里，**选最保守的方案继续**；用户回来后逐条确认即可。
> 状态：`[ ]` 待确认 · `[x]` 已自决（写明理由）

| # | 问题 | 保守选择 / 现状 | 状态 |
|---|------|-----------------|------|
| Q01 | `requires-python >= 3.14` 会排除 3.12/3.13 环境（如 DigitalTwin 自己的 .venv） | 用户明确要 3.14；uv 可自动拉 3.14 解释器，不构成障碍。试点在本仓库 `.venv` 中运行、只读访问 DigitalTwin | [x] |
| Q02 | 标题稳定 ID 写法：行末 `{#sec:id}`（自定义后处理）还是标题上方块属性行（mdit `attrs_block`） | 选行末 `{#id}`：与图 `{#fig:}` 一致、少一行 | [x] |
| Q03 | 图组/子图 v1 支持深度 | v1：连续多个 Figure 视为图组，子题 `(a)` `(b)` 写在图题文字里；不做自动子图编号与并排布局 | [ ] |
| Q04 | 无渲染后端时目录为空（仅域） | 构建成功但 build.json 标 `toc_refreshed=false`，`verify` 报 warn；交付构建要求 `--require pdf:word` | [ ] |
| Q05 | LibreOffice 后端不刷新目录/页码域 | 仅作"便捷预览"，报告里标注；不做 UNO 宏刷新 | [ ] |
| Q06 | 文献数据源格式 | v1：`references.toml` 结构化字段；BibTeX 导入与旧 Markdown 清单迁移放项目层脚本（阶段 6） | [ ] |
| Q07 | GB/T 7714—2025（2026-07-01 实施）格式化差异 | 未拿到条款，**标"条款待核"**；只实现 2005/2015 顺序编码制的共有格式并在 profile 里显式标注依据版本 | [ ] |
| Q08 | 包许可证 | 暂标 Proprietary（私有仓库）；公开前由用户定 | [ ] |
| Q09 | 阶段 6 试点如何"只读"访问 DigitalTwin | 清单放本仓库 `private/pilot/`（gitignore），`source_root` 显式声明绝对路径只读；所有产物写到本仓库 `private/pilot/build/` | [ ] |
| Q10 | `docx-manager` 在 PyPI 上是否重名 | 本地包名即可；发布前再查 | [ ] |
| Q11 | 封面 v1 只由 `[meta]` 驱动，不解析 Markdown | 简单可靠；复杂封面可后续加 `source` | [ ] |
| Q12 | 图组布局：并排/堆叠、每行上限、子图题位置 | v1 由 profile `[figure_group]` 给默认（每行 ≤2，宽高比 > 1.4 堆叠，沿用旧实现阈值思路但改为配置） | [ ] |
| Q13 | 子式编号（旧稿 `\tag{3.4a}`）：一个公式块多行各自编号 | `$$ {#eq:id sub}`：按行拆成独立段落，各有制表位与 `(3.4a)`；`[@eq:id@b]` 引用子式 | [ ] |
| Q14 | 四级标题：旧稿用加粗行/`（1）` 段冒充 | 允许 `####`，默认不编号，样式 `heading.4`；是否编号由 profile | [ ] |
| Q15 | 旧稿迁移是否纳入工具 | 迁移器属项目层脚本（阶段 6 试点），因为它只认识 DigitalTwin 的旧拼法；核心只提供"迁移预览报告"的通用机制（显示号一致性核对） | [x] |
| Q16 | `图3.11A` 字母后缀插入号在比赛模板/国标中是否合规 | 未知；新工具自动编号后不再出现，迁移预览列出受影响引用 | [ ] |
| Q17 | 对账层（`ASSET/*`）诊断固定用规则**默认**级别，不走 profile / 项目决议：项目把 `ASSET/LOW-RESOLUTION` 设为 `off`，`lint` 与 `assets check` 照报。与 `error-codes.md`"最低级别 info（可关）"不符（ADR 008 O6） | 宁可多报：现状保留，未改。修法明确（`Diagnostic` 的级别改从决议后的 `EffectiveRule` 取），等确认是否要 `off` 真能关掉资产诊断 | [ ] |
| Q18 | SVG → PNG 转换缓存的键只含内容哈希，不含转换参数与转换器版本（任务书要求含）；缓存在系统临时目录、跨项目共享、无淘汰。参数今天是常量所以正确；升级 resvg 后会命中旧缓存（ADR 008 O10） | 键或目录名带上 resvg 版本即可修；未改，因为今天不会出错，改动要重算所有缓存 | [ ] |
| Q19 | PDF 级字体检查 `verify._expected_fonts` 仍硬编码一份字体表（违反 H6），与 `project_fonts`（读基准模板 `styles.xml`）是两套事实源（ADR 008 O11） | 只服务 PDF 级的 `FONT-UNEXPECTED`，没动。待定：PDF 级改用 `project_fonts` | [ ] |
| Q20 | 模板样式只经主题引用字体（`w:asciiTheme` 等）时，`project_fonts` 读不到字体名，`ASSET/SVG-FONT-MISSING` 因"没有依据"不判（ADR 008 O12，代码阅读，未实验） | 保守：宁可不报，不猜 | [ ] |
| Q21 | 清单 schema 层诊断（`CFG/SCHEMA`）的位置用**绝对路径**，语义层用相对名 `assets.toml`——同一文件两种写法；绝对路径让输出依赖机器，不利于金样比对（ADR 008 O15） | 未改。拟：schema 层也改成相对项目根 | [ ] |
| Q22 | `.gitattributes` 的模式解析不认宏属性 `[attr]lfs`、否定行 `!path`、反斜杠转义与字符类 `[...]` 的完整语义（ADR 008 O5 的剩余部分） | 带目录、`**`、`-filter` 取消、嵌套目录都已按 git 语义实现；剩下这几种少见写法不认。是否改用 `git check-attr`（要起子进程、要求目录是 git 仓库）另议 | [ ] |
| Q23 | 文本格式里 `LFS-POINTER` / `TEMPLATE-LFS-POINTER` 的建议文本仍带一段定位用的 oid 注释（`（oid sha256:…）`），整行复制去执行会带上多余参数（ADR 008 O14） | `deps --format json` 的 `pull_command` 是干净的。待定：建议文本是否完全不带注释 | [ ] |
| Q24 | `--quiet` 会把 `assets check --markdown-only` 的提醒行（"仅看 Markdown：不检查文件是否存在…"）压掉，只剩一行看似通过的 `0 error, 0 warn, 0 info`——脚本里这么搭会把"没检查"误读成"通过"（`docs/assets-and-lfs.md` §10.1 L9） | 未改：`--quiet` 按设计压提示行，而这句恰好是唯一说明"这次没检查"的。保守选择是文档写明规避（脚本里不要对 `--markdown-only` 用 `--quiet`，判断用 JSON 的 `markdown_only` 字段）。待定：这句是否应升级为"结果"不受 `--quiet` 压 | [ ] |
