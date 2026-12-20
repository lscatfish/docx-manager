# 资源清单与 Git LFS 方案

> 状态：**方案文档**（阶段 0 勘察结论 + 阶段 4 实施计划）。`docxmgr assets` 命令在阶段 4 实现。
> 关联：任务书 §5；`docs/stage-0/survey-assets.md`（DigitalTwin 现状勘察）。

## 1. 勘察结论（为什么是从零建立）

DigitalTwin 的 `.gitignore:149` 把 `Materials/**` 整体忽略，`**.png/**.svg/**.jpg/**.jpeg` 全局忽略（:167-170）；`git ls-files` 为 0；被查 1118 个文件 **0 个 LFS 指针**。图片与交付件既不在 Git 也不在 LFS——全靠本地目录。阶段 4 的 LFS 方案是**建立**，不是迁移；不改老仓库。

## 2. 原则

| 原则 | 含义 |
|---|---|
| 按需入库 | 哪些二进制走 LFS 由**项目自己的 `.gitattributes`** 声明；不默认给所有 zip/docx/输出开 LFS |
| 文本默认普通 Git | Markdown、TOML、脚本、小型 CSV、可直接审阅的文本 SVG 走普通 Git；很大或机器生成的 SVG 可由项目显式入 LFS（"扩展名是 svg 就一定不用 LFS"不成立） |
| 稳定 asset ID | 资源清单里每个素材一个 ID；路径可变、ID 不变；正文引用 ID 或相对路径，工具解析到文件 |
| 来源可追 | 每条记录源路径/格式、用途、许可或私有范围；必要时记录源数据版本、生成命令、转换参数、校验值、替代资产 |
| 渲染不改源 | 输出图、临时 PNG、缩略图、成品一律在缓存/构建目录；**不提交每次 build 结果** |
| 缺失即报错 | LFS 指针未拉取 → 报 asset ID、路径、预期类别、最小补拉命令；**不塞占位图**、不以"文件存在"放行 |
| 本地优先 | 默认构建只用本地；不自动 clone、不拉全库、不把凭据交给模型 |

## 3. 资源清单 `assets.toml`

```toml
schema_version = 1

[[assets]]
id = "fig-arch"                 # 稳定 ID（[A-Za-z0-9_-]+）
path = "assets/architecture.svg" # 相对项目根
media_type = "image/svg+xml"     # 可选；缺省按魔数判定（扩展名与内容不符 → ASSET/MEDIA-TYPE-MISMATCH）
sha256 = "<64 hex>"              # 可选；给出则校验（ASSET/HASH-MISMATCH）
embed = "native"                 # native（SVG 原生 + PNG 后备）| png | auto
fallback = "assets/architecture.png"  # native SVG 的 PNG 后备；缺省由转换器生成到缓存
width_mm = "120"                 # 可选默认显示宽
license = "proprietary"          # SPDX 标识 | proprietary | unknown（缺 → ASSET/NO-LICENSE）
source = "self-drawn"            # self-drawn / teammate-draft / software-screenshot / site-photo / vendor-material / publication / statistics / generated
privacy = "private"              # public / internal / private
derived_from = "fig-arch-src"    # 由哪个资产生成（可再生缓存必填）
transform = "rasterize(scale=4)" # 派生参数
```

字段分组（采纳 `survey-assets.md` §9.2 建议）：A 身份（id/path/media_type/sha256/duplicate_of）· B 几何与字体（view_box/width/height/fonts）· C 来源与许可（source/license/privacy）· D 派生（derived_from/transform/variant_group）· E 文档绑定（referenced_by/status）· F 产物补充（writer_app/is_generated/preview_pdf/revision_counts）。

## 4. LFS 指针与缺资产错误

LFS 指针文件特征：以 `version https://git-lfs.github.com/spec/v1` 开头的纯文本（约 130 字节）。`docxmgr assets check` 对每个被引用资产：

1. 文件不存在 → `ASSET/MISSING`（error）
2. 开头是 LFS 指针 → `ASSET/LFS-POINTER`（error，**不可关闭**）：报 asset ID、路径、预期类别（图片/模板/审阅底稿）、`oid sha256`、大小，以及**最小补拉建议**：`git lfs pull --include="<path>"`（只拉这一个）；多个缺失给合并后的 `--include` 列表。
3. sha256 与清单不符 → `ASSET/HASH-MISMATCH`（error）
4. 越出项目根 → `ASSET/OUTSIDE-ROOT`（error）

## 5. 预检与按需拉取

```bash
docxmgr assets list                 # 按部件列出依赖：asset ID → 路径 → 状态（ok / missing / lfs-pointer / hash-mismatch）
docxmgr assets check                # 只看 Markdown + 清单，不渲染；缺什么报什么（阶段 4）
docxmgr assets check --part ch-3    # 只查某一章的依赖
docxmgr assets fetch --plan         # 打印最小 `git lfs pull --include=…` 命令，不执行
```

离线复建说明：`git clone` → `docxmgr assets check` → 按提示 `git lfs pull --include=<列表>` → `docxmgr build`。构建过程不联网。

## 6. SVG 策略与安全

- **策略在资产条目**（`embed`），不靠文件名：`native` = 原生嵌入（python-docx 直写 `asvg:svgBlip` + PNG 后备，已验证 Word 渲染为矢量）；`png` = 转栅格；`auto` = SVG 原生 + 后备，缺转换器则降级 png 并记 warn。
- **安全规则**（`ASSET/SVG-UNSAFE`，不可关闭）：`<script>`、事件属性（`onload=` 等）、外链脚本、`foreignObject`、外部实体；`ASSET/SVG-EXTERNAL`（warn）：外链 CSS/字体/图片、DOCTYPE（DigitalTwin 的 70 份 SVG 里有 10 份带 DOCTYPE、1 份外链 CSS）。
- **中文字体**：SVG 内活文本（DigitalTwin 52/70 份含活文本，字体 SimSun/TNR/Microsoft YaHei）在渲染环境缺字体时会回退——`template check` 与 PDF 级 `FONT-UNEXPECTED` 负责发现；文档建议线图转曲或登记字体依赖。
- **分辨率**：栅格图按显示尺寸算有效 DPI，低于 `raster_min_dpi`（默认 300）报 `ASSET/LOW-RESOLUTION`（warn）。
- **转换缓存**：键 = sha256(svg 内容) + 目标宽/DPI + 转换器名与版本（**不按 basename、不按 mtime**——旧实现的串图根源）。转换器：`resvg-py`（可选 extra `svg`），缺失报 `ASSET/CONVERTER-MISSING` 并给安装命令。

## 7. `.gitattributes` 模板（项目按需开启）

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

`docxmgr init` 写入的骨架 `.gitattributes` 只含文本规则，LFS 行全部注释——由项目决定。

## 8. 托管 LFS 与自管/私有 LFS 的取舍

| 维度 | 托管（GitHub/GitLab LFS） | 自管/私有 LFS 服务器 |
|---|---|---|
| 配置成本 | 近零（`.gitattributes` 即可） | 需部署与维护（如 `lfs-server`、Artifactory、MinIO + 自建） |
| 存储与流量 | 按配额计费；流量有上限 | 自控，但备份、带宽自理 |
| 权限 | 随仓库权限 | 需单独配 ACL |
| 备份恢复 | 供应商负责 | 自理（必须纳入备份计划） |
| 适用 | 中小素材、私有仓库 | 大素材、合规要求离线/内网、流量成本敏感 |

初版不部署 LFS 服务、不改现有远端、不跑历史迁移、不事先定固定大小门槛（DigitalTwin `.gitattributes` 的"二进制 >50 kB"是它自己的约定，不写进工具）。数百页不是唯一指标，看实际依赖与素材体积。超大原始录像、仿真全量、CAD、SQLite 可后置到独立私有归档，主仓只留数据索引、来源、校验与绘图脚本；DVC/对象存储可后评估，不是第一版前提。

## 9. 阶段 4 实施清单（任务树 s4-*）

asset schema 已定义（`config/datafiles.py`）；待实现：`assets list/check/fetch --plan`、LFS 指针检测、SVG 安全体检、resvg 转换与内容键缓存、`.gitattributes` 模板、缺对象/缺转码失败模拟测试、两项目互不污染测试。
