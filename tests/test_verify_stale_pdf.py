"""verify 不得把"旧产物 + 失败的渲染"报成"已验证"（ADR 005：报告里不能有假的"已验"）。

这些测试不需要真实的 Word / LibreOffice：把 docx_to_pdf 整个换掉，既确定又快。

背景（子代理实跑抓到，2026-12-20）：verify --build --pdf --backend X 在渲染失败时，会把 build/ 里
上一次的 PDF 当作本次产物验收，并标成"后端 X"，退出 0，--require pdf:X 也放行。
根因是把三件事混为一谈：文件是否存在（H9 保证旧产物还在，所以几乎永远为真）、本次是否真的渲染了、
用户要求哪个后端（这是意图，不是事实）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from helpers import _run, init_project


def _fake_pdf(path: Path) -> None:
    """写一个一页、带文字的合法 PDF。用 pypdf（核心依赖）——不手拼 PDF 语法、不装新东西。
    页面必须有文字，否则会被 verify 如实报成 PDF/BLANK-PAGE；字体要用项目模板声明过的
    （基准模板的西文字体 Times New Roman），否则会被如实报成 PDF/FONT-UNEXPECTED。
    字体名带 6 个大写字母加号的子集前缀——真实渲染器导出 PDF 时都这么写（只嵌用到的字形）；
    不带前缀的 /TimesNewRomanPSMT 会被 pdfium 当成标准字体改名叫 Times-Roman。"""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    w = PdfWriter()
    page = w.add_blank_page(width=595, height=842)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/ABCDEF+TimesNewRomanPSMT"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 770 Td (stub) Tj ET")
    page[NameObject("/Contents")] = w._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        w.write(f)


@pytest.fixture
def proj(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    import docxmgr.render.document as rd

    root = init_project(tmp_path, title="报告")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n正文一段。\n", encoding="utf-8"
    )

    # 假装渲染成功（不依赖本机装没装 Word / LibreOffice）。PDF 必须在这个函数里写出：
    # build_project 调完它就去写 build.json（要读 PDF 算 sha256）。
    def fake_render(
        docx: Path, pdf: Path, *, backend: str = "auto", update_fields: bool = True
    ) -> str:
        _fake_pdf(Path(pdf))
        return "word"

    monkeypatch.setattr(rd, "docx_to_pdf", fake_render)
    return root


def _artifact(root: Path, suffix: str) -> Path:
    """build/ 里唯一一个带该后缀的产物。文件名按 project_id（带日期），不写死。"""
    found = [p for p in (root / "build").iterdir() if p.name.endswith(suffix)]
    assert len(found) == 1, f"build/ 里 {suffix} 应恰有 1 个，实际 {found}"
    return found[0]


def test_happy_path_records_backend_in_build_json(proj: Path, capsys):
    """渲染成功：build.json 记下"是谁渲染的、产物指纹是什么"，供之后不带 --build 的 verify 用。"""
    assert (
        _run(
            ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"]
        )
        == 0
    )
    rec = json.loads(_artifact(proj, ".build.json").read_text(encoding="utf-8"))
    assert rec["backend"] == "word" and len(rec["pdf_sha256"]) == 64
    out = capsys.readouterr().out
    assert "已验证级别：pdf（后端 word，1 页）" in out, out


def test_verify_without_build_reads_backend_from_record_not_from_user(proj: Path, capsys):
    """不带 --build：后端来自 build.json（事实）。用户传的 --backend 是意图，证明不了文件是谁渲染的。"""
    _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"])
    capsys.readouterr()
    # 产物是 word 渲染的；用户却说 libreoffice——报告必须是 word
    assert _run(["-C", str(proj), "verify", "--levels", "pdf", "--backend", "libreoffice"]) == 0
    assert "已验证级别：pdf（后端 word，1 页）" in capsys.readouterr().out


def test_verify_rejects_record_when_pdf_was_replaced(proj: Path, capsys):
    """PDF 被换过（sha256 不一致）：记录不再说明它的来源，按未知来源处理、不验。"""
    _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"])
    capsys.readouterr()
    pdf = _artifact(proj, ".pdf")
    pdf.write_bytes(pdf.read_bytes() + b"\n% replaced\n")
    assert _run(["-C", str(proj), "verify", "--levels", "pdf", "--require", "pdf"]) == 1
    out = capsys.readouterr().out
    assert "未知渲染后端" in out and "已验证级别：pdf" not in out, out


def test_stale_layout_after_rebuild_without_pdf_is_not_verified(proj: Path, capsys):
    """子代理读 diff 推出、实测证实的第二个洞：改稿后只 build（不带 --pdf）。
    PDF 仍是原份、指纹对得上，但 DOCX 已重新生成——那份 PDF 对应的是**旧版面**。
    只核 PDF 指纹不核 DOCX 指纹时，5 页的旧 PDF 能给已经变成 7 节的新稿"验收通过"。"""
    assert (
        _run(
            ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"]
        )
        == 0
    )
    capsys.readouterr()
    (proj / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n正文。\n\n## 方法 {#sec:c}\n\n另一段。\n",
        encoding="utf-8",
    )
    assert _run(["-C", str(proj), "build"]) == 0  # 只重建 DOCX
    assert _run(["-C", str(proj), "verify", "--levels", "pdf", "--require", "pdf"]) == 1
    out = capsys.readouterr().out
    assert "上一次构建的版面" in out, out
    assert "已验证级别：pdf" not in out and "后端 word" not in out, out
    # 重新导出后恢复可验
    assert (
        _run(
            ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"]
        )
        == 0
    )
    assert "已验证级别：pdf（后端 word，1 页）" in capsys.readouterr().out


def test_missing_pdfium_does_not_count_pdf_as_verified(proj: Path, monkeypatch, capsys):
    """缺 pypdfium2：以前先 ran.append("pdf") 再调 verify_pdf，导入失败时"pdf"已留在 ran 里——
    报告既写"已验证 pdf"又写"未验证：缺 pypdfium2"，--require pdf 与 --strict 都被放行。
    顺带：什么都没验时不得打印"（后端 word，None 页）"。"""
    import builtins

    assert (
        _run(
            ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"]
        )
        == 0
    )
    capsys.readouterr()
    real_import = builtins.__import__

    def no_pdfium(name, *a, **k):
        if name == "pypdfium2":
            raise ImportError("No module named 'pypdfium2' (simulated)")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pdfium)
    base = ["-C", str(proj), "verify", "--levels", "pdf", "--backend", "word"]
    assert _run([*base, "--require", "pdf"]) == 1
    out = capsys.readouterr().out
    assert "已验证级别：（无）\n" in out, out  # 没有"（后端 word，None 页）"后缀
    assert "缺 pypdfium2" in out, out
    assert _run([*base, "--require", "pdf:word"]) == 1
    assert _run([*base, "--strict"]) == 1


def test_record_is_found_by_pdf_location_and_must_claim_that_pdf(proj: Path, capsys):
    """记录描述的是**这一份** PDF：
    · 记录按 PDF 的位置找——--docx 指到别处、--pdf-file 指向有记录的 PDF 时应能验（以前误报未知来源）；
    · 候选记录必须自认是这份 PDF——把 PDF 复制到别处，不得借默认位置那份记录通过验收。"""
    assert (
        _run(
            ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"]
        )
        == 0
    )
    capsys.readouterr()
    pdf = _artifact(proj, ".pdf")
    docx = _artifact(proj, ".docx")
    elsewhere = proj / "elsewhere.docx"
    elsewhere.write_bytes(docx.read_bytes())
    code = _run(
        [
            "-C",
            str(proj),
            "verify",
            "--levels",
            "pdf",
            "--docx",
            str(elsewhere),
            "--pdf-file",
            str(pdf),
        ]
    )
    assert code == 0 and "已验证级别：pdf（后端 word，1 页）" in capsys.readouterr().out

    orphan = proj / "orphan.pdf"  # 内容相同，但没有自己的记录
    orphan.write_bytes(pdf.read_bytes())
    assert (
        _run(
            [
                "-C",
                str(proj),
                "verify",
                "--levels",
                "pdf",
                "--pdf-file",
                str(orphan),
                "--require",
                "pdf",
            ]
        )
        == 1
    )
    out = capsys.readouterr().out
    assert "未知渲染后端" in out and "已验证级别：pdf" not in out, out


def test_failed_render_with_stale_pdf_is_not_reported_as_verified(
    proj: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    """子代理抓到的缺陷：先成功导出一份 PDF，再让后端不可用。
    旧 PDF 因 H9 原样留着——但它是上一次的产物，不是这一次的。"""
    import docxmgr.render.document as rd
    from docxmgr.render.backend import RenderBackendError

    assert (
        _run(
            ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "pdf"]
        )
        == 0
    )
    capsys.readouterr()
    pdf = _artifact(proj, ".pdf")
    before = (pdf.stat().st_mtime_ns, pdf.stat().st_size, pdf.read_bytes())

    def failing(*a, **k):
        raise RenderBackendError("未找到 LibreOffice（soffice）")

    monkeypatch.setattr(rd, "docx_to_pdf", failing)
    base = ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "libreoffice"]

    code = _run([*base, "--levels", "source,docx,pdf"])
    out = capsys.readouterr().out
    assert "已验证级别：source, docx\n" in out, out  # pdf 不在列
    assert "后端 libreoffice" not in out, out  # 不得把旧 PDF 标成用户要求的后端
    assert "未找到 LibreOffice" in out, out  # 带上真实原因
    assert "PDF/NOT-VERIFIED" in out, out
    # 要了 --pdf 而没出 PDF：与 build --pdf 同一条诊断、同样退出 1。
    # 以前只记一条 warn、退出 0——"要了 PDF 而没出"在 verify 里居然算通过（cli.md §15 旧第 1 条）。
    assert code == 1, out
    failed = [ln for ln in out.splitlines() if "BUILD/PDF-FAILED" in ln]
    assert len(failed) == 1 and "[error]" in failed[0] and "未找到 LibreOffice" in failed[0], out

    # 要求了就必须失败——以前这三种都退出 0
    assert _run([*base, "--levels", "pdf", "--require", "pdf"]) == 1
    assert _run([*base, "--levels", "pdf", "--require", "pdf:libreoffice"]) == 1
    assert _run([*base, "--levels", "pdf", "--require", "pdf:word"]) == 1
    assert _run([*base, "--levels", "source,docx,pdf", "--strict"]) == 1

    # H9：失败的构建不覆盖上一次的有效产物
    assert (pdf.stat().st_mtime_ns, pdf.stat().st_size, pdf.read_bytes()) == before
