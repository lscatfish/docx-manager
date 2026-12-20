# 阶段 0：只读勘察报告

> **性质**：本目录是勘察档案，含私有工程（DigitalTwin）路径与规则摘要，**仅本地留档**；公开发布前需脱敏或移除。
> **原则**：只读、不重构、不迁移、不运行会原地改文件的旧脚本。证据全部带"路径:行号"或"文件 + XML 部件"。
> 完成时间：2026-12-20。原始记录见 `survey-*.md`（子代理分头勘察，lead 抽查核对）。

## 0. 结论摘要（TL;DR）

1. **旧实现是"项目专用直接格式渲染器"**：手写正则解析 Markdown（未知内容静默降级、无位置）、打开官方模板后用直接格式覆盖一切、编号与交叉引用全是手写纯文本（222 处）、构建时静默改写正文、图片/术语/白名单写死在代码、目录必须 Word COM。这些正是任务书要解决的合并难、样式漂移、溯源难的技术根源。
2. **三层边界可行且必要**：核心只做机制（解析→中立模型→编号→引用/资产解析→规则引擎→模板样式渲染→编排→三级验收→审阅回收）；profile 声明 roles/编号模式/样式映射/版式参数/规则级别/术语；项目实例放清单、正文、资产、文献、模板与私有例外。DigitalTwin 的全部硬编码都能归入后两层（survey-build §12 迁移表）。
3. **官方模板不是可用样式模板**（95% 直接格式、无 Caption/TOC/公式样式、手敲目录、OLE 公式）→ 基准模板改为"声明式样式规格 → `template build` 生成"，参考文档用 `template measure` 测量（ADR 004 修订）。
4. **规范来源三层且互相冲突**：官方模板实测 → 国标（只有标准号、无条款）→ 团队偏好；文档旧于实现与源稿（20 处冲突）。规则登记表按 TEMPLATE/NATIONAL/TEAM/LEGACY/TOOL 分类，所有词表与阈值进 profile/项目，核心零项目知识。
5. **LFS 从零开始**：Materials 整体被 gitignore，0 个指针；阶段 4 是建立而非迁移。
6. **技术路线全部本机验证通过**（Py3.14/uv）：latex2mathml→Office XSL→OMML 与 pandoc 兜底在真实语料 223/223；原生 SVG 嵌入不需 COM；resvg-py 转换质量足够；Word COM / LibreOffice / pdfplumber 可用。
7. **历史来稿形态单一**（只有 ins/del + 批注，锚点完整），回收器 v1 可覆盖；但 WPS 往返改写结构、作者信息需脱敏。
8. **旧验收的教训**："合规才检查"的选择器、无"未验"状态、规则一周内 5 次语义反转 → 新框架按语义选择对象、显式列"未验证项"、规则带 ID 与版本。

## 1. 证据表：真实入口与实际行为

| # | 真实路径 | 它是什么 | 实际行为（关键事实） | 证据 | 应保留的效果 | 移往哪一层 |
|---|---|---|---|---|---|---|
| E01 | `tools/report/README.md` | 工具链手册 | 两条命令 `build.py --out` / `verify.py`；README:51 写"旧版 docx 删掉，只留最新" | README.md:23-51 | 两条命令的简洁入口思想 | 不照搬"删旧版"（任务书要求保留历史） |
| E02 | `tools/report/build.py` | 构建入口（PEP 723） | `build_docx(draft)` → Word COM：`insert_word_svg` → `Fields.Update` → `TablesOfContents(1).Update` → `format_toc` → `Repaginate` → `SaveAs(12)` → `ExportAsFixedFormat(…,17)`；临时目录建在输出目录旁，成功后 `replace` | build.py:50-106 | 原子替换；Word 刷目录/页码/PDF 的完整流程与各阶段计时 | 核心（编排 + 可选 Word 后端） |
| E03 | `tools/report/verify.py` | 验收入口 | 四步 `verify_math → verify_spaces → verify_quotes → page_audit`，每步返回 `{规则: 不合格数}`；退出码 0/1/2 | verify.py:12-43 | 分步汇总表 + 退出码约定 | 核心（验收框架） |
| E04 | `tools/report/build/report_source.py` | 选稿范围与用词常量（**有未提交本地改动**） | 全部项目硬编码：`TITLE_LINE/TOC_*`、`IMAGE_LIMIT_MM`、`MATH_PT`、`SVG_WIDTH_PT/FIGURE_GAP_PT`（按文件名特例）、`WORD_SVG`（20 个路径白名单）、`ABBREVIATIONS/PRODUCT_NAMES/MACHINES/ALIASES`；`chapter_paths` glob `正文/第[1-5]章_*.md` 并按文件名关键字排除 | report_source.py:5-87 | ——（全部是项目数据） | profile（版式/字体/术语默认值）、项目清单（章节顺序、特例、白名单） |
| E05 | `tools/report/build/docx_math.py` | 公式 → OMML | latex2mathml → Office `MML2OMML.XSL` → OMML；预处理表；失败判据 `[\ $ _ ^]`；结构补 `m:ctrlPr` + 字号；独立公式两处制表位 + `（编号）` | docx_math.py:32-112 | 原生可编辑公式、制表位编号、失败检测 | 核心（后端链，ADR 003）；预处理中的项目宏 → profile |
| E06 | `tools/report/build/table_format_config.py` | 表格参数 | `OUTER=12/INNER=6`（1/8 磅）；按**表头元组**硬编码 12 张表列宽百分比；预览尺寸常量 | table_format_config.py:3-32 | 三线表线宽数值本身（作为 profile 默认值的参考） | profile `[layout.table]`（线宽）；列宽 → Markdown 表格属性/项目配置（按表 ID，不按表头文字） |
| E07 | `tools/report/build/build_docx.py` `parse_md` | Markdown 解析 | 手写正则逐行状态机（非 AST）；识别 1–3 级标题、独立图片行、`$$` 块、管道表、`^图…`/`^^表…` 题注、`$…$`/`\(…\)`、`[T1]` 类工作号；**四级标题/列表/代码/链接/HTML 全部落入正文且静默拼接**；不保留源行号 | survey-build §5（B:432-520，已抽查） | ——（整体替换） | 核心：markdown-it AST + 白名单方言（ADR 002） |
| E08 | `build_docx.py` 模板处理 | 模板用法 | `docx.Document(模板)` 打开官方附件 → 填封面（6 个下划线段、队伍分两行）→ 清空封面之后正文 → body 末尾 `sectPr` 作"干净种子"（删 header/footer/pgNumType/titlePg 引用）→ **页边距统一覆盖为 20 mm**；Heading 1–3 与 docDefaults 被直接改写（关 autoSpaceDE/DN） | survey-build §2（B:524-539、957-1050、1090-1099） | 保留封面节/种子节思路；关中西文自动间距的做法记入 profile 选项 | 核心：只读打开模板、清正文、按映射用样式（ADR 004）；页边距不再硬覆盖 |
| E09 | `build_docx.py` 图片链 | 图片 | 路径 `ROOT/src → IMG_DIR/src → ROOT/正文/src` 先命中者胜（无重名告警、可越出根目录）；最大 150×190 mm；非白名单 SVG 用 **PyMuPDF 4×** 栅格化到 `图片/架构图_png/<stem>.png`，缓存键 = stem + mtime（**串图风险**）；白名单 20 个 SVG 以文本标记占位、再由 Word COM `InlineShapes.AddPicture` 原生嵌入；逐文件名宽度/间隙/`srcRect` 裁切特例；组图 >4 张越界；缺图写灰色"图待补"占位 | survey-build §7（B:108-273；R:11-47） | 原生 SVG 保真、尺寸上限思路、占位不冒充成品 | 核心：资产解析（ID/哈希/越界/重名报错）、原生 SVG 用 python-docx 直嵌（已验证，见 work-log 18:31）、转换器 + 内容键缓存；白名单/特例 → 资源清单逐项声明 |
| E10 | `build_docx.py` 表格 | 表格 | 表级 `tblBorders` 全 nil + 单元格 `tcBorders` 三线（外 1.5 pt、表头下 0.75 pt；"合计"行上再加线）；列宽按表头元组查表，查不到 `autofit=True`；`cantSplit` + 首行 `tblHeader`；表后补 6 pt 空段；表内略览图 | survey-build §8（B:277-430；T:3-32） | 三线表实现、重复表头、禁拆行 | 核心：按 profile 线宽写边框；列宽由表格属性/自动布局；**不用空段垫距**（改用段后距） |
| E11 | `build_docx.py` + `docx_math.py` | 公式 | 独立公式 = Normal + 两制表位 + `（tag）`（全角括号、TNR 12 pt）；`\tag{}` 原样作编号；**公式后不插空段**；转换失败抛错无回退、无源位置 | survey-build §9；docx_math.py:32-112 | 原生 OMML、制表位编号、公式后无空段 | 核心：后端链 + 归一化 + 失败带位置（ADR 003）；编号由工具生成 |
| E12 | `build_docx.py` 文献 | 文献 | `定稿引文顺序：` 决定基础顺序；工作号 → 首现编号；`[n]` 上标；连续 ≥3 合并 `[7-9]`；条目纯文本自清单；**缺文献不报错**（保存后才打印） | survey-build §10（B:798-807、945-954、1199-1210） | 上标与区间合并（profile 可配） | 核心：`references.toml` + GB/T 7714 版本化格式化器 + 缺键 error |
| E13 | `build_docx.py` 交叉引用 | 引用 | 图/表/公式/章节引用**全是纯文本**；无 REF/SEQ/书签（仅 TOC、前置 PAGEREF、页脚 PAGE 三类域）；编号全部来自源稿 | survey-build §11 | —— | 核心：稳定 ID + 自动编号 + 书签 + 预填结果的 REF 域 |
| E14 | `build_docx.py` 分节/目录 | 节与目录 | 摘要复用种子节（upperRoman 从 1）；目录新节；正文新节 decimal 从 1；每章新节（删 start 保持连续）；页眉 = 固定赛事全称 + 右侧节名；`fldSimple TOC \o "1-3" \h \z \u` 占位，**必须 Word COM 更新** | survey-build §4（B:542-633、1053-1145） | 罗马/阿拉伯分节页码、目录层级 3 | profile roles（页码格式/重启/页眉文字）；目录刷新交后端并在元数据标注 |
| E15 | `build_docx.py` `clean_spaces()` | 文本清洗 | 17 条主规则 + 题注模式：构建时**直接改写**文本（去中英文间空格、半角→全角、直引号→弯引号、范围号→～、补单位空格…）；公式跳过，代码/链接/数值不跳过；48 个数据驱动回归用例 | survey-build §6（B:670-734；Q:27-93） | 规则本身（作为 zh profile 默认词表/正则的参考）与回归样例思路 | 核心：lint 报告 + `--fix`（带 diff）；**构建不再静默改字** |
| E20 | `Materials/报告格式要求.md` 等 8 份规范 | 规范来源 | 三层优先级"官方模板实测 → 国标 → 惯例"（格式:3、用语:189-192）；国标**只有标准号无条款**；文档旧于实现与源稿，冲突 20 处（题注分隔符、装订线、标题间距、人称、术语表…） | survey-specs §1/§2/§8（已抽查 page_audit.py:258、用语:186） | "量模板、不凭印象"的原则 | `docs/rule-registry.md`：类别分 TEMPLATE/NATIONAL/TEAM/LEGACY/TOOL；词表全部进 profile/项目 |
| E21 | `Materials/参考文献清单.md` | 文献 | GB/T 7714—2005 顺序编码制；v25 实引 27 条（J14/S5/EB3/M2/C2/CP1）；条目全用半角标点；类型码含 `[Z]`；工作号体系 `[T]/[S]/[V]/[G]/[C]` + `-N` 续条；清单自身 4 处不一致 | survey-specs §5（已抽查 文献:108） | 著录格式样例（作为格式化器金样参考） | 核心：GB/T 7714 版本化格式化器；数据 → `references.toml` |
| E16 | `.gitignore`、`.gitattributes` | LFS/Git 现状 | **`Materials/**` 整体被忽略**（.gitignore:149），`**.png/**.svg/**.jpg/**.jpeg` 全局忽略（:167-170）；`git ls-files` 为 0 → 图片/交付既不在 Git 也不在 LFS；被查 1118 文件 **0 个 LFS 指针**；`.gitattributes` 对 `.docx/.pdf/.png…` 有 LFS 规则但对 Materials 无效，**无 svg 规则** | survey-assets §2（已抽查 .gitignore:145-170） | —— | 阶段 4 的 LFS 方案是**从零建立**，不是迁移：项目自定 `.gitattributes`（哪些二进制入库）+ 资源清单；文档/默认不"全开 LFS" |
| E17 | `Materials/图片/`（218 文件 63.0 MB） | 图片资产 | 136 png（1 份实为 JPEG）/70 svg（全实体）/8 jpg·jpeg；**7 组 14 份字节级重复、45 组同名变体**、三套图号并存；`架构图_png/` 是 4× 栅格化可再生缓存；SVG：script/外链/@import/foreignObject 全 0，10 份内嵌位图（4 份位图套壳）、**52 份含中文活文本**（SimSun/TNR/Microsoft YaHei）、1 份外链 CSS 且无 viewBox、10 份带 DOCTYPE；来源只在 整理清单 以自由文本登记，**许可记录为 0** | survey-assets §1/§3/§8 | 矢量线图保 SVG、照片保栅格的原则 | 资源清单字段（survey-assets §9.2）：id/path/media_type(按魔数)/sha256/duplicate_of/view_box/fonts/source/license/privacy/derived_from/transform；SVG 安全规则（禁外链/DTD/脚本） |
| E18 | `Materials/交付/`（1280 文件 4.24 GB）、`交付/DOCX版本管理/` | 交付与版本谱系 | 版本管理 README:3 "按 SHA-256 合并同内容入口，旧文件不移动、不覆盖"；:15-18 四条规则（外部稿按底稿版号存入、保留原件与修订批注、**原稿/修订稿/当前正文三方核对**、正式稿新版本号落地、旧稿不删除、CSV 记录路径/字节/SHA-256/同版预览）；`DOCX清单.csv` 130 行 111 内容；v25–v113 仅缺 v57 正式稿；**v54/v75/v79 顶层"正式合成稿"实为 WPS 另存**（v79 原始生成物已丢失）；v49–v65 docx 内部时间戳冻结；交付目录混入工作树快照与原始数据 | survey-assets §5/§6（已抽查 DOCX版本管理/README.md:1-40） | **保留历史与来源**的版本索引思路（哈希去重、类型区分、同版预览配对） | 核心：`versions list`/索引（阶段 5）；项目层：版本号与命名约定 |
| E19 | `交付/DOCX版本管理/外部来稿/{v79,v104,v105,v111}/` | 历史来稿（阶段 5 实证样本） | v79 两份修订来稿 17,591,301 / 17,592,760 B（ins 102/134、del 20/28、格式修订 rPr 3/3 + pPr 1/2，WPS，修订按"2.1 及以前/之后"拆分）；v104 电控批注 36,208,297 B（20 批注 1 作者、ins 21/del 39、0 移动、0 格式修订，Word，`trackRevisions` 开）；v104 队友稿 19,042,527 B（8 批注，WPS）；v105 机构来稿 20,837,513 B（2 批注，WPS）；9 份来稿修订**只有 ins/del**；批注锚点完整；**WPS 往返会重压缩媒体并把 `w:hyperlink` 改成 `HYPERLINK` 域**；作者信息分布在 `w:author`/`dc:creator`/`lastModifiedBy`/`people.xml` 四处 | survey-assets §6.3/§7 | —— | 核心：回收器 v1 覆盖 ins/del + 批注即可处理现有全部样本；不靠媒体哈希对图；同时支持 `w:hyperlink` 与 `HYPERLINK` 域；提供作者脱敏选项 |
| E22 | `tools/report/verify/`（page_audit.py 1130 行等） | 旧验收 | 四步共 **65 个规则键**（math 4、spaces 13、quotes 5、page_audit 37、一致性 6）；退出码 0/1/2，**无"后端缺失未验"码**；分页不用 COM `Information`：Word **只读**打开 → `Repaginate` → 导出 PDF → pymupdf 读页脚文字当"实际页码"；目录页码 = DOCX 目录文字 vs PDF 页脚；依赖 pymupdf `get_drawings/cluster_drawings/find_tables`；**"合规才检查"选择器**：题注只查已居中或 `^^ ` 开头（PA:547）、正文缩进只查字号恰为 12 磅的段（PA:513）、目录只查样式名以 `toc ` 开头、空段只认行距 400 twips、上标只认直接格式；26 条盲区（SVG 真伪、外链、字体嵌入、LFS、修订批注残留、文献格式、源稿↔产物一致性、后端信息、英文稿…） | survey-verify §1/§2.3/§7.3（已抽查 PA:44-56、547、513） | 分步汇总表、只读导出、PDF 页脚当页码的做法 | 核心：验收框架（分级 + "未验证项"栏 + 后端版本记录）；选择器改为**按语义样式/角色**而非"已合规的格式"；pdfplumber 等价能力阶段 3 核对 |
| E23 | `git log -- tools/report`（11 提交，12-14～12-20） | 历史缺陷 | 17 条曾修缺陷（目录为空 v9–v12、版本号硬编码、栅格化丢箭头、公式检查依赖本机临时文件、心得体会特例被误判、标题编号间距、题注与图表间被插空段、版式只能手改 Word、空段/软回车垫行、图题紧接表题无间距、页眉横线被当图、题注分隔符连字符→点号、空格清洗各类错、人称禁用词、三线表线宽 0.24 磅量化、模板自身题注缺陷…）；**5 条规则一周内语义反转**（公式后空段、小标题段距、人称、题注分隔符、图题留白）→ 规则必须带 ID 与版本，验收报告记录规则集版本 | survey-verify §5.2/§5.3 | 回归测试候选清单 | 核心：规则注册表带 `since`/版本；build.json 记录 profile 版本 |
| E24 | `Materials/报告大纲.md`、`正文/`（12 文件）、`前置与附录/`（5 文件） | 稿件组织 | 正文角色**只靠文件名**判定（通配符 `第[1-5]章_*.md` + 关键字黑名单，R:82-87）；`正文/` 12 个文件里 **7 个不是正文**（5 写作要点 + 2 内容大改）；封面/摘要/心得体会/附录角色硬编码在 build_docx.py；大纲过期：62 个编号标题仅 40 个与实际同名，第 1 章缺 1.4 本章小结，三代结构并存；**LF/CRLF 混用（6/12 文件）** | survey-outline §1/§2.3（已抽查 第4章:61-68、第2章:44-51、100-107） | —— | 显式清单 `[[parts]]`（角色 + 顺序 + 稳定 ID）；读入统一 LF，lint 提示 CRLF；建议 `.gitattributes` |
| E25 | 5 章正文（1,798 行 159 KB） | 实际方言 | 图片 108（标准 93 + `![[…]]` 15；全中文相对路径，三种路径基准）；图题 `^ 图X.Y` 79、表题 `^^ 表X.Y` 38 + 附表 8；独立公式 47 全带 `\tag{}`、行内 176、宏 36 种；管道表 43；引文 28 组 `[S1]`/`[S1-2，S1-3]`/`[G6][G7]`；交叉引用 **222 处全是纯文本**（图 104/表 57/附表 11/式 15/节 23/章 12）且全部可解析；字母后缀插入号 `图3.11A`、`表4.3A/B`、`\tag{3.4a}`；四级标题用加粗行/`（1）` 段冒充；`> ` 被借作"原样保留"标记（心得体会 32 段）；图组 = 管道表放图（5 处）或连续图片行共用一题（8 处）；**文件名内嵌图号与题注不符 26 处**；无代码块/脚注/注释/分页标记 | survey-outline §2–§4 | ——（方言整体升级为受限 Markdown） | 迁移映射表见 ADR 002 §"兼容映射"；显示号由工具生成，文件名不再承担编号 |
| E26 | markdown-it-py 对旧稿的实测退化 | 迁移风险 | `![[` 变普通文字；图与 `^` 图题间无空行时并段（28 处）；图组管道表后的图题被吞成表格行（第 2 章 5 处）；`心得体会.md` 变 32 个独立引用块 | survey-outline §2.3 | —— | 迁移必须用**专用转换器**（识别旧标记后产出新语法），不能直接把旧稿喂给新解析器；迁移预览逐条列出改写并核对"显示号不变" |
| E27 | `Materials/官方通知/附件2 …编写模版.docx`（10 页 257 段） | 官方模板实体 | 改自高校毕业设计模板（core.xml title "重庆大学本科学生毕业设计（论文）"，created 2024-11-23、modified 2026-12-06）；**18 个样式**（段落 12/字符 4/表格 1/编号 1），标题 1–3 定义与实际标题格式完全不符且未使用，**无 Caption/TOC 1–3/heading 4/表格样式/公式样式**；244 段 Normal + 直接格式；A4、10 节，页边距 2.0 cm + **gutter 1.0 cm**（实际左缘 3 cm、版心 16.0 cm；节 3 左右 2.5 cm、节 9–10 1.9 cm）；行距固定 20 pt；正文宋体/TNR 小四两端对齐；标题黑体三号居中 / 小三 / 四号 / 宋体小四加粗"1）"列表；**目录手敲 28 条无 TOC 域**；4 个页脚页码是硬编码文字；题注无 SEQ（表题在表上、图题在图下浮动文本框）；表格 1 个四线表全 0.5 pt `tcBorders`、无 tblHeader；公式 0 个 OMML、14 个 OLE（Equation 3.0）；GB/T 7714-2005 只出现在批注框 TX#36（写作"7714-2005"） | survey-template §1–§9（子代理 zipfile+lxml 只读） | 批注框里的规范性要求（页边距 20 mm、表头宋体五号居中、合计用四线表否则三线表、公式用编辑器、插图矢量）与实测有效格式（§10.4） | 项目层：**测量值 + 批注要求 → `template.toml` → 生成的项目适配模板**；原件只读登记为 `derived_from` |
| E28 | `官方通知/…第6号通知.docx/.pdf` | 交付要求 | 研究报告**须 PDF 格式**提交；内容含第 5 号通知第一项任务 5 点；按附件 2 模板；**2026-12-30 24 时前**由预报名联系人经官网提交；企业选题附录材料；作品名称全中文；**未规定**文件名/页数/字体 | survey-template §12.1（docx P19/P25，PDF p.2） | —— | 试点验收必须以 **Word 导出 PDF** 为准（LibreOffice 仅预览）；profile `deliverable = "pdf"` |

### 关键实例定位（任务书 §2 要求各找一例）

| 例 | 位置（`Materials/` 相对） | 原文（截取） | 实际行为 | 应保留的效果 | 移往哪一层 |
|---|---|---|---|---|---|
| 正文图引用 | `正文/第1章_绪论.md:11` | `…如图1.1所示。` | 纯文本，`clean_spaces` 只规范空格 | 可读的"图X.Y"文字 | 核心：`[@fig:id]` → REF 域（显示"图3.1"） |
| 跨章编号引用 | `正文/第2章_空间模型.md:175`；`正文/第1章_绪论.md:104` | `…驱动配置见表3.12。`；`…见第3.5节。` | 纯文本，不校验目标存在 | 引用与题注同步 | 核心：`[@tab:id]`/`[@sec:id]`，断链报错 |
| 原生 SVG | `正文/第1章_绪论.md:106`；`正文/第3章_…:443` | `![[图片/架构图/系统架构图_负责人版.svg]]`；`![](架构图/图3-8_…svg)` | 命中 `WORD_SVG` 白名单 → 文本占位 → COM `AddPicture` | 矢量保真、文字可缩放 | 核心：python-docx 直嵌 `asvg:svgBlip`（已验证）；是否原生由**资源清单逐项声明**（`embed = "native"`） |
| SVG 转 PNG | `正文/第4章_孪生体与运动分析.md:146` 等非白名单 | `![隔板式爬坡传送带的工作示意](自制图/v105/隔板式爬坡传送带_示意.svg)` | PyMuPDF 4× → `架构图_png/<stem>.png`，mtime 缓存 | 有栅格后备可用 | 核心：转换器（resvg-py）+ 内容键缓存；策略来自 profile/资产声明 |
| PNG | `正文/第1章_绪论.md:13` | `![自制图/图1-1_….png](自制图/图1-1_….png)` | alt = 路径（无题注信息）；题注来自下一行 `^ 图1.1 …` | 栅格源图直接嵌入 | 核心：alt 即题注；资产 ID |
| 题注挨着另一种题注 | `正文/第4章_…:63-67`；`第1章_绪论.md:25→27、114→116` | `^ 图4.3 …` / 空行 / `^^ 表4.2 …` | 图题段后 20 pt，表题 `keepNext`，不插空段 | 图题与表题之间 20 pt 间距且各贴自己的图表 | profile `[layout.caption] gap_between_pt = 20`；核心用段后距实现（DOCX/PDF 级验收） |
| 图题紧挨另一图题 | `正文/第2章_空间模型.md:102-106` | 图 / `^ 图2.8` / 图 / `^ 图2.9` | 两个独立单图，各自 keepNext 贴图 | 各图贴各题 | 同上（Figure 块自带 keep-with-next） |
| 图组/子图 | `正文/第2章_空间模型.md:45-50`；`第4章_…:184-187` | 管道表：图片行 + `（a）…` 图名行 + 总图题；两行图片共用一题 `（a）… （b）…` | 无边框表格并排 / 逐张堆叠；标签 `abcd` 超过 4 张越界 | 并排子图 + 子图题 + 总图题 | 核心：FigureGroup 语法（连续图 + `: 总题 {#fig:id}`），布局与每行上限由 profile |
| 已有 Word 修订 | `交付/DOCX版本管理/外部来稿/v79/*.docx`（2 份） | ins 102/134、del 20/28、rPrChange 3/3、pPrChange 1/2（WPS） | 目前靠人工三方核对 + 逐项核对 JSON | 修订/批注可追溯、原件保留 | 核心（阶段 5）：修订与批注分离提取、三方核对、dry-run 候选补丁 |

（E07 起待 survey 回收后补：章节组织、模板样式、图片/LFS、验收规则、历史修订样例）

## 2. 现状流程：现在 输入 → 处理 → 产物 → 检查

```
输入（Materials/，全靠目录名与文件名 glob 约定）
├─ 官方通知/附件2*.docx ──────────────┐ 排版基准（打开后清正文，仅留样式/封面节/种子 sectPr）
├─ 正文/第[1-5]章_*.md（按文件名排除"写作要点"等）─┤
├─ 前置与附录/封面.md、摘要.md、心得体会.md、附录*.md ─┤
├─ 参考文献清单.md（"定稿引文顺序：" + 工作号→著录表）──┤
└─ 图片/**（SVG 白名单 20 个走原生；其余 PyMuPDF→架构图_png/*.png）
                                        │
处理 ① build_docx.py（python-docx）     ▼
   parse_md：手写正则逐行 → 块（h/imggrp/math/table/figcap/tabcap/p）
   emit_block：套样式 + 大量直接格式；clean_spaces() 构建时改写文本；
   编号全部来自源稿；[T1]→上标编号；TOC 域占位；原生 SVG 留文本标记
                                        │ draft.docx（临时目录，位于交付目录旁）
处理 ② build.py（Word COM，pywin32）    ▼
   insert_word_svg（AddPicture 替换标记）→ Fields.Update → TOC.Update
   → format_toc（TOC1-3 字体缩进）→ Repaginate → SaveAs(12) → ExportAsFixedFormat(17)
                                        │
产物                                   ▼
   交付/研究报告_vN_日期.docx + _预览.pdf（replace 到位）
   交付/DOCX版本管理/（历史来稿与产物归档 + DOCX清单.csv）
                                        │
检查 ③ verify.py（四步，任一不合格 exit≠0）▼
   verify_math（公式数/残留）→ verify_spaces（中英文/单位/题注间距）
   → verify_quotes（引用上标/弯引号）→ page_audit（Word COM 分页：标题段距、页眉页码、
   孤行、空白页、表线、列对齐、图位、表位、一致性：序号体例/机构名/缩写首现/人称/图表引用/标点）
```

**现状的痛点（对应任务书目标）**

| 痛点 | 证据 | 新工具的应对 |
|---|---|---|
| 正文选择靠 glob + 文件名排除，写作要点/过程稿混在同目录 | R:82-87；正文目录含 `第N章_写作要点.md`、`内容大改_*.md` | 显式清单 `[[parts]]` 锁定顺序与角色；未入清单的 .md 给 `MD/FILE-NOT-IN-MANIFEST` |
| 未知 Markdown 静默降级为正文，无位置 | B:443-520 | AST 白名单 + 带位置的诊断；未知构造报错 |
| 编号/交叉引用全靠手写，重排不同步 | survey-build §11 | 稳定 ID + 自动编号 + 书签/REF 域 + 解析表 |
| 文本在构建时被静默改写 | B:670-734 | lint 只报告；`--fix` 给 diff；构建不改字 |
| 排版参数/术语/白名单写死在代码 | R:5-87；T:3-32 | profile + 项目清单 |
| 图片重名/越界/缓存串图/占位冒充 | survey-build §7 | 资产清单 + 哈希 + 越界/重名/LFS 指针报错 |
| 缺文献不报错 | B:1263-1268 | `BIB/UNKNOWN-KEY` 为 error，构建失败 |
| 目录必须 Word COM；无 Word 得到半成品 | B:1137-1145；E:60-78 | 后端可选，元数据标注 `toc_refreshed`，`verify` 列"未验证项" |
| 产物与临时文件写进交付目录；"旧版删掉" | E:98-106；README:51 | 输出到 `build/`，原子替换；版本索引保留历史 |

## 3. 目标架构：三层边界

见 `docs/decisions/000-三层边界.md`。要点：

```
通用核心 docxmgr（wheel，无项目知识）
   ▲ 机制：清单/profile 加载、受限 Markdown→中立模型、编号、引用/资产解析、
           规则引擎、DOCX 渲染（模板 + 语义样式映射）、编排、三级验收、审阅回收
profile（声明式 TOML，可换可锁版本）：roles、编号模式、样式映射、版式参数、
           引用文字、图像策略、文献样式、规则级别/参数/例外、术语表
项目实例：document.toml + assets.toml + references.toml + Markdown + 资源 + 基准模板(只读)
```

## 4. 规范登记草表

见 `docs/rule-registry.md`（由 survey-specs / survey-template 的发现整理；每条含规则 ID、对象、行为、来源/类别、可自动判定程度、默认级别、正反例、测试）。

## 5. 依赖选择与验证

详见 `docs/decisions/001-工具链.md`、`003-公式后端链.md`；本机验证记录见 `docs/work-log.md`（2026-12-20 18:10）。

| 关注点 | 选择 | 已验证 |
|---|---|---|
| Markdown 解析 | markdown-it-py 4.4（CommonMark）+ mdit-py-plugins 0.8（dollarmath）+ 5 条自定义小规则 | ✅ 插件能力与边界已测（标题 `{#id}`、`$$…$$ {#id}`、表后题注需自定义） |
| DOCX 生成 | python-docx 1.2 + lxml 6.2 | ✅ |
| 公式 | latex2mathml 3.81 → Office XSL（首选）/ pandoc 3.9（跨平台兜底） | ✅ 两条链均出 OMML；`aligned`/`\widehat`/`\tag` 的坑已记录 |
| PDF 检查 | pdfplumber 0.11 + pypdf 7.4 | ✅ 可取字体名/坐标 |
| 渲染后端 | Word COM（pywin32 312，可选）/ LibreOffice headless（可选，标注） | ✅ 均在本机跑通 |
| SVG → PNG | resvg-py 0.5（abi3 wheel，候选；阶段 4 定） | ⏳ |
| 配置 | TOML（tomllib / tomli-w） | ✅ |

## 6. 两套最小验证样例（证明通用性，全部合成、无私有内容）

| | 样例 A | 样例 B |
|---|---|---|
| 主题 | **设备验收报告**（中文） | **Sensor Calibration Report**（英文） |
| 结构 | 封面(meta) → 摘要 → 目录 → 正文 3 章（概述 / 验收方法 / 结果与结论）→ 参考文献 → 附录 A（记录表） | 正文 2 章（无封面、无摘要、无参考文献）→ 附录；页码连续不重启 |
| profile | `zh-technical-report`（基线） | `en-technical-report`（英文变体：Fig./Table、无中文标点规则、千分位规则不同） |
| 模板 | 合成模板 A：A4、上下 25.4/左右 20 mm… 宋体/黑体/Times New Roman、三线表 | 合成模板 B：Letter、Calibri/Cambria、不同标题字体与行距、带列表样式 |
| 图 | 1 张 SVG 线图（原生嵌入）+ 1 张 PNG（栅格）+ 1 个图组 | 1 张 SVG（按策略转 PNG）+ 1 张 PNG |
| 表 | 2 张三线表（含右对齐数字列） | 1 张 |
| 公式 | ≥6 条（行内 + 独立含编号、矩阵、cases） | ≥3 条 |
| 交叉引用 | 图/表/式/节 各 ≥1 | 图/表/式 |
| 文献 | 3 条（期刊/专著/电子资源） | 无（证明角色可缺省） |
| 验收 | source + docx + pdf(word) | source + docx + pdf(word 或 libreoffice 标注) |

同一 wheel、同一 CLI，只换 `document.toml` 指向不同目录；测试断言两项目产物互不污染、核心源码无任何路径/术语硬编码。

## 7. 里程碑（与任务树一致）

| 阶段 | 过关证据 | 状态 |
|---|---|---|
| 0 只读勘察 | 本报告（证据表 E01–E28 + 关键实例表 + 现状流程 + 痛点对照）、六份 survey（build/specs/template/assets/verify/outline）+ 标准核对、`docs/rule-registry.md` 草表、ADR 000–006、依赖与技术验证（work-log 18:10–19:05）、两套样例定义（§6） | **完成**（2026-12-20，tag `stage-0`） |
| 1 独立包与规范骨架 | 无 DigitalTwin 的目录可 `uv run docxmgr init` 合成项目；schema/markdown-spec/authoring-guide/error-codes 齐全 | 未开始 |
| 2 最小生成闭环 | 样例 A/B 出 DOCX，含标题/表/图/公式/交叉引用；Word 渲染核对 | 未开始 |
| 3 格式检查器与规则库 | 历史 bug 回归集绿；lint 有位置、JSON/文本输出；三级验收分开报告 | 未开始 |
| 4 资源清单与 LFS | 缺对象/缺转码失败模拟；两项目互不污染 | 未开始 |
| 5 Word 审阅与归档 | 基线登记、修订/批注分离、三方核对 dry-run；历史来稿实证 | 未开始 |
| 6 DigitalTwin 试点 | 只读适配、先一章后整份；真实 DOCX/PDF 与差异报告 | 未开始 |

## 8. 需确认问题

见 `docs/open-questions.md`。

## 9. 阶段 0 期间完成的技术验证（均在本机 Py3.14 + uv 环境，脚本在 `.scratch/`，结论见 work-log）

| 验证 | 结果 | 对设计的影响 |
|---|---|---|
| 全部候选依赖 cp314 wheel | ✅ | ADR 001 |
| latex2mathml → Office `MML2OMML.XSL` → OMML | ✅；真实语料 223/223 | ADR 003 首选后端 |
| pandoc 批量兜底 | ✅ 223/223，0.33 s | ADR 003 兜底后端 |
| markdown-it-py + mdit 插件边界 | ✅ 摸清（标题 `{#id}`、`$$…$$ {#id}`、表后题注需自定义规则） | ADR 002 |
| python-docx 直嵌原生 SVG（`asvg:svgBlip`） | ✅ Word 渲染为矢量并保留 | 取代"文本标记 + COM AddPicture" |
| resvg-py SVG→PNG | ✅ 质量/速度足够 | 可选 extra `svg` |
| Word COM 字段刷新/目录/PDF；LibreOffice headless | ✅ | 可选后端，分级标注 |
| pdfplumber 取字体/坐标 | ✅ | PDF 级验收可行（表线/图位的等价能力阶段 3 核对） |
