# XY-200 型伺服控制器验收报告

Markdown 是唯一正文主稿；Word/PDF 是构建产物。

```bash
uv run docxmgr lint                       # 源稿级检查（只报告，不改字）
uv run docxmgr build                      # Markdown → build/<项目id>.docx（可选 PDF）
uv run docxmgr verify                     # 源稿 / DOCX / PDF 三级验收
uv run docxmgr rules explain TEXT/QUOTE-STRAIGHT   # 查看某条规则的生效级别与来源
```

- 正文：`body/`、`front/`、`appendix/` 下的 `.md`，写法见 `docs/markdown-spec.md`
- 图片：`assets/`，在 `assets.toml` 登记（ID、来源、许可、哈希）
- 文献：`references.toml`
- 排版基准模板：`templates/base.toml`（规格）→ `templates/base.docx`（生成物，勿手改）
