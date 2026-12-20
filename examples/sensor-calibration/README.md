# Sensor Calibration Report

Markdown is the single source of truth; Word/PDF are build artifacts.

```bash
uv run docxmgr lint                                # source-level checks (report only, never rewrites)
uv run docxmgr build                               # Markdown → build/<project-id>.docx (optional PDF)
uv run docxmgr verify                              # source / DOCX / PDF verification
uv run docxmgr rules explain TEXT/SPACE-UNIT       # effective level and origin of a rule
```

- Manuscript: `.md` under `body/`, `front/`, `appendix/` (syntax: `docs/markdown-spec.md`)
- Images: `assets/`, registered in `assets.toml` (ID, source, license, hash)
- References: `references.toml`
- Typesetting base template: `templates/base.toml` (spec) → `templates/base.docx` (generated; do not hand-edit)
