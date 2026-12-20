# 阶段 5 勘察：历史来稿的修订 / 批注 XML 结构（只读、脱敏）

> 2026-12-21。只读 `D:/code/DigitalTwin/Materials/交付/DOCX版本管理/外部来稿/`（H2），不运行其脚本、不写其目录。
> 作者一律用代号（作者 1 = 电控批注人，与阶段 0 勘察 `docs/stage-0/survey-assets.md` §7 一致）；**真实姓名、
> `w:initials`、批注原文都不记录**（正文文字只记长度）。探针脚本 `.scratch/probe_revisions.py`（不入库）。
> 仅本地留档；公开发布前需脱敏复查。

## 1. 样本：v104 电控批注稿（Word 16 产出；ins 21 / del 39 / 批注 20）

| 元素 | 形态 | 对回收器的含义 |
|---|---|---|
| `<w:ins w:id w:author w:date w16du:dateUtc>` → 包着若干 `<w:r>`，文字在 `<w:t>` | 21 对 | 插入的文字直接可读 |
| `<w:del …>` → 包着 `<w:r>`，文字在 **`<w:delText>`**（不是 `w:t`） | 32 对 + **7 自闭合** | 自闭合的 `<w:del/>` 是**段落标记被删**（合并段落），里面没有文字——只配对会漏 7 个 |
| `<w:commentRangeStart w:id/>` … `<w:commentRangeEnd w:id/>` + `<w:commentReference w:id/>` | 20 / 20 / 20，无孤儿 | 批注锚点完整；范围可能跨多个 run |
| `comments.xml` 的 `<w:comment w:id w:author w:date w:initials>` → 若干 `<w:p>`，文字在 `<w:t>` | 20 条 | **`w:initials` 含真名**——输出里绝不能带 |
| `<w:rPrChange>` / `<w:pPrChange>` | 0 / 0（v79 两份有 3+3 / 1+2） | 纯格式修订：可见不采纳 |
| `<w:moveFrom>` / `<w:moveTo>` | 0 / 0 | 现有样本没有；遇到就标待人工 |
| `w16du:dateUtc`、`w14:paraId`、`w:rsid*` | Word 16 扩展属性 | 解析要容忍未知属性与命名空间 |

## 2. 对设计的三条直接影响

1. **替换的识别以段落为单位，不能靠"del 紧跟 ins"**：按相邻匹配只找到 7 对，而 del 39 / ins 21——多数替换在同一段落里，
   del 与 ins 之间隔着书签、其它 run。规则：同一段落（`<w:p>`）内既有 del 又有 ins → 该段落是"替换"候选；
   只有 del → 删除；只有 ins → 插入。
2. **自闭合 `<w:del/>` 是段落合并**，与文字删除分开登记（它改变段落结构，影响锚点）。
3. **WPS 往返会改写结构**（阶段 0 §7.3 第 4 条）：同一底稿 Word 36.2 MB / WPS 19.0 MB，超链接变域、SVG 改 Override。
   读取器只用 `word/document.xml` + `word/comments.xml` 的标准元素，不碰媒体、不靠目录结构。

## 3. 其余 8 份来稿的形态（阶段 0 已计数，此处只记对读取器的要求）

- 纯批注稿（v75 / v104-WPS / v105）：只有 `comments.xml`，没有修订 → 输出只有批注意见，没有候选补丁。
- 纯修订稿（v79 ×2 / v111）：ins/del + 少量 rPrChange/pPrChange → 替换 / 删除 / 插入 + 格式修订（可见不采纳）。
- 没有任何一份有 moveFrom/moveTo、表格单元格修订、已解决 / 回复标记——遇到就是样本外，标待人工。
