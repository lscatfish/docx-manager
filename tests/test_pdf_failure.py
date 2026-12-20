"""--pdf 没出 PDF 时要有诊断（BUILD/PDF-FAILED），且带后端给的原因；诊断要进 emit 的输出。

以前只说"PDF 未生成"：后端给的原因躺在 result.unverified 里只在成功分支打印，诊断还是加在 emit 之后。
真实场景：全新 venv 只装 wheel[svg,pdf] 跑 build --pdf——Word 后端缺 pywin32，用户看不出该装什么。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import init_project


def _ns(root: Path) -> argparse.Namespace:
    return argparse.Namespace(
        project_dir=root,
        base_dir=root,
        pdf=True,
        backend="auto",
        output=None,
        strict=False,
        keep_going=False,
        format="json",
        quiet=True,
        debug=False,
    )


def test_pdf_failure_emits_diagnostic_with_reason(tmp_path: Path, monkeypatch, capsys):
    import docxmgr.render.backend as backend
    import docxmgr.render.document as document
    from docxmgr.commands import build as build_cmd

    def boom(*a, **k):
        raise backend.RenderBackendError(
            "无可用渲染后端。word: 缺少可选依赖 win32com：安装 docx-manager[word]"
        )

    monkeypatch.setattr(document, "docx_to_pdf", boom)  # build_project 里按名引用
    root = init_project(tmp_path, title="pdf 失败")
    rc = build_cmd.run(_ns(root))
    out = capsys.readouterr().out
    d = json.loads(out)
    assert rc == 1, rc
    hits = [x for x in d["diagnostics"] if x["rule_id"] == "BUILD/PDF-FAILED"]
    assert len(hits) == 1, [x["rule_id"] for x in d["diagnostics"]]
    assert "docx-manager[word]" in hits[0]["message"], hits[0]["message"]
    assert hits[0]["severity"] == "error"
    # DOCX 仍写出：PDF 失败不该连累 DOCX
    assert list((root / "build").glob("*.docx")), "DOCX 没写出"


def test_backend_error_names_missing_extra(monkeypatch):
    import docxmgr.render.backend as backend

    def no_win32(*a, **k):
        raise ModuleNotFoundError("No module named 'win32com'", name="win32com.client")

    monkeypatch.setattr(backend, "_word_docx_to_pdf", no_win32)
    with pytest.raises(backend.RenderBackendError, match="docx-manager\\[word\\]") as ei:
        backend.docx_to_pdf(Path("x.docx"), Path("x.pdf"), backend="word")
    assert "win32com" in str(ei.value)
