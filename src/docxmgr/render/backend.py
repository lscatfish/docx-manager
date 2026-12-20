"""渲染后端：DOCX → PDF（Word COM 首选 / LibreOffice 兜底）→ 页图。给 build --pdf 与 verify 用。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


class RenderBackendError(RuntimeError):
    pass


def word_available() -> bool:
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Word.Application"):
            return True
    except OSError:
        return False


def libreoffice_path() -> Path | None:
    for env in ("DOCXMGR_LIBREOFFICE",):
        if os.environ.get(env):
            p = Path(os.environ[env])
            if p.is_file():
                return p
    w = shutil.which("soffice")
    if w:
        return Path(w)
    for base in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))  # noqa: SIM112
        / "LibreOffice/program/soffice.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))  # noqa: SIM112
        / "LibreOffice/program/soffice.exe",
    ):
        if base.is_file():
            return base
    return None


def docx_to_pdf(docx: Path, pdf: Path, *, backend: str = "auto", update_fields: bool = True) -> str:
    """返回实际使用的后端名（"word" | "libreoffice"）。失败抛 RenderBackendError，不写半成品。"""
    docx, pdf = Path(docx).resolve(), Path(pdf).resolve()
    backends = ["word", "libreoffice"] if backend == "auto" else [backend]
    errors: list[str] = []
    for b in backends:
        try:
            if b == "word":
                _word_docx_to_pdf(docx, pdf, update_fields=update_fields)
            elif b == "libreoffice":
                _lo_docx_to_pdf(docx, pdf)
            else:
                raise RenderBackendError(f"未知渲染后端 {b!r}")
            return b
        except Exception as exc:
            errors.append(f"{b}: {_describe_backend_exc(b, exc)}")
    raise RenderBackendError("无可用渲染后端。" + "；".join(errors))


_MISSING_DEPS = {
    # 后端 → (缺失的模块, 该装的)：只装 wheel 的用户看不出 win32com 属于哪个 extra
    "word": {"win32com": "docx-manager[word]（pywin32，仅 Windows）"},
    "libreoffice": {},
}


def _describe_backend_exc(backend: str, exc: Exception) -> str:
    if isinstance(exc, ModuleNotFoundError):
        hint = _MISSING_DEPS.get(backend, {}).get((exc.name or "").split(".")[0])
        if hint:
            return f"缺少可选依赖 {exc.name}：安装 {hint}"
    return f"{type(exc).__name__}: {exc}"


def _word_docx_to_pdf(
    docx: Path, pdf: Path, *, update_fields: bool = True, save_updated: bool = False
) -> None:
    """Word COM：更新域/目录 → 导出 PDF。

    **默认不把刷新后的域写回 .docx**：Word 的 SaveAs 会重写整个 styles.xml（styleId 变成 a1/14/21、
    样式名本地化为"书目1"、删掉未用样式、插入空段），破坏我们精心构建的结构——正是 ADR 007 说的
    "Word 重写 XML"的有损面。.docx 保留 python-docx 写出的干净 OOXML；目录在 Word 打开时按 F9 刷新
    （verify 的 DOCX/TOC-FIELD 对这种占位只记 info，不当 error）。save_updated=True 仅供实验/调试。
    """
    import win32com.client

    tmp_docx = docx.with_suffix(".tmp.updated.docx")
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        dc = word.Documents.Open(str(docx), AddToRecentFiles=False, ReadOnly=not save_updated)
        try:
            if update_fields:
                dc.Fields.Update()
                for toc in dc.TablesOfContents:
                    toc.Update()
            dc.Repaginate()
            tmp = pdf.with_suffix(".tmp.pdf")
            dc.ExportAsFixedFormat(str(tmp), 17)  # wdExportFormatPDF
            tmp.replace(pdf)
            if save_updated and update_fields:
                dc.SaveAs2(str(tmp_docx), FileFormat=16)  # wdFormatXMLDocument
        finally:
            dc.Close(False)
        if save_updated and update_fields and tmp_docx.is_file():
            tmp_docx.replace(docx)  # 文档已关闭，文件不再被锁
    finally:
        word.Quit()


def _lo_docx_to_pdf(docx: Path, pdf: Path) -> None:
    soffice = libreoffice_path()
    if soffice is None:
        raise RenderBackendError("未找到 LibreOffice（soffice）")
    with tempfile.TemporaryDirectory(prefix="docxmgr-lo-") as td:
        r = subprocess.run(
            [str(soffice), "--headless", "--convert-to", "pdf", "--outdir", td, str(docx)],
            capture_output=True,
            timeout=180,
            check=False,
        )
        out = Path(td) / (docx.stem + ".pdf")
        if r.returncode != 0 or not out.is_file():
            raise RenderBackendError(
                f"LibreOffice 转换失败 rc={r.returncode}: {r.stderr.decode('utf-8', 'replace')[:300]}"
            )
        shutil.copyfile(out, pdf)


def pdf_page_count(pdf: Path) -> int:
    import pypdfium2 as pdfium

    return len(pdfium.PdfDocument(str(pdf)))


def pdf_to_pngs(
    pdf: Path, out_dir: Path, *, scale: float = 1.5, pages: list[int] | None = None
) -> list[Path]:
    import pypdfium2 as pdfium

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    outs = []
    for i in range(len(doc)):
        if pages is not None and i not in pages:
            continue
        p = out_dir / f"p{i + 1:03d}.png"
        doc[i].render(scale=scale).to_pil().save(p)
        outs.append(p)
    return outs
