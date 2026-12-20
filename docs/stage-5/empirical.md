# 阶段 5 实证：历史来稿走完整流程（2026-12-21 03:15）

> **仅本地留档，公开发布前需脱敏。** 本文件只有计数与哈希前缀，没有来稿正文、作者名、批注内容。
> 来稿原件在 `D:/code/DigitalTwin/Materials/交付/DOCX版本管理/外部来稿/`，**只读**（H2）；
> 实证时复制到 `.scratch/`（gitignore）再 `review import`，**不进 tests/、examples/、wheel**（H5，brief.md:106）。

## 做了什么

对每份历史来稿：在合成样例项目上 `build` → `review export`（登记基线）→ `review import <来稿副本>` → `review compare <id>`。
检查：两步退出码；归档状态；**归档记录 / 比较结果 / 屏幕输出**里是否出现 `w:author` 或 `w:initials` 的真名；归档原件是否与来稿逐字节相同。
脚本：`.scratch/empirical_flow.py`（一次性，不入库）。

## 结果

| 来稿 | 大小 | sha256[:12] | import | 归档状态 | 改动摘要（段） | compare | 作者/initials 属性 | 泄漏 | 原件逐字节 |
|---|---:|---|---|---|---|---|---:|---:|---|
| v104 电控批注（Word） | 36,208,297 | `8a48d0959da6` | 0 | unresolved | comment_only 1，delete 11，insert 1，replace 6 | rc 0，unresolved，0 条 | 1 / 1 | 0 | ✓ |
| v104 批注稿 | 19,042,527 | `d4e49f69f49e` | 0 | unresolved | comment_only 8 | rc 0，unresolved，0 条 | 1 / 1 | 0 | ✓ |
| v105 标注版 | 20,837,513 | `0846a6c883f5` | 0 | unresolved | comment_only 2 | rc 0，unresolved，0 条 | 1 / 1 | 0 | ✓ |
| v79 修订（2.1 以前） | 17,591,301 | `900aa4996a9b` | 0 | unresolved | delete 5，insert 4，replace 3 | rc 0，unresolved，0 条 | 0 / 0 | 0 | ✓ |
| v79 修订（2.1 之后） | 17,592,760 | `4a6d793a598a` | 0 | unresolved | delete 5，insert 5，replace 7 | rc 0，unresolved，0 条 | 0 / 0 | 0 | ✓ |
| v111 修改版 | 37,256,647 | `ef7b10b00a29` | 0 | unresolved | delete 1，replace 21 | rc 0，unresolved，0 条 | 0 / 0 | 0 | ✓ |
| v75 | 16,267,487 | `2e55ee544f8f` | 0 | unresolved | comment_only 14 | rc 0，unresolved，0 条 | 1 / 1 | 0 | ✓ |

**7/7 走通，零泄漏，原件逐字节归档。** 最大的 37 MB 也正常。

## 怎么读这张表

1. **全部 `unresolved` 是如实的，不是缺陷。** 这些来稿的书签是旧构建器的 `_Toc…` / `ReportAbstract`，没有本项目导出的 `_Ref_*` 锚点。
   工具按 brief.md:104 "没有可靠基线或锚点，输出待处理，不静默猜段"：`compare` 退出 0、`items` 为空、说明里写清"先确认来稿是从哪份审阅稿改的"。
   `import` 的核对表仍能列出每条改动的锚点位置 / 类型 / 删了什么 / 加了什么 / 批注意见——**可审计提取**做到了；**合并**没有做，也没假装做了。
2. **能对上锚点的路径由合成样例覆盖**（`tests/test_review_threeway.py`）：来稿用本项目 build 出的 docx 注入修订，书签是 `_Ref_*`，走到 `anchored → candidate / conflict`。
3. **旧书签体系的映射属阶段 6 适配层**（H6：核心不认识具体项目的书签约定）。真实的"把 v104 的批注回收进本项目"要等那一层。
4. 改动摘要里的类型数与阶段 0 勘察表（`docs/stage-0/survey-assets.md` §7）的元素计数一致（ins / del / 批注）；段落级分类（replace / delete / insert）是本阶段新增的。
5. 作者信息：v104 ×2、v105、v75 各有 1 个作者与 1 个 initials 属性；v79 ×2、v111 没有。归档记录里作者已换代号（作者1）。

## 诚实边界

- 本实证只证明**读取、归档、脱敏、待处理路径**在真实来稿上正确；**没有**证明真实来稿能合并进本项目（它们对不上锚点）。
- 没有用 Word 打开归档的原件验证"Word 还认"——原件是逐字节复制，理论上不变；渲染后端验证见阶段 3。
- 读取器只认 `word/document.xml` + `word/comments.xml` 的标准元素；WPS 私有扩展、脚注 / 尾注 / 文本框里的修订不在覆盖范围（阶段 0 勘察的 9 份里没见到）。
