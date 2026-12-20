"""真实渲染测试（标记 word）：需要桌面版 Word。普通 CI 上没有 Word → 整个模块 skip；
Windows 本机 / self-hosted runner 上运行。这是阶段 2 "可核对渲染" 的自动化证据。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from docxmgr.render.backend import word_available

pytestmark = pytest.mark.word

EXAMPLES = Path(__file__).parents[1] / "examples"
EXPECTED = {
    "acceptance-report": {
        "pages": 11,
        "must_have": ["摘　要", "目　录", "验收方法", "（2.2a）", "参考文献", "附录A"],
    },
    "sensor-calibration": {
        "pages": 4,
        "must_have": ["Contents", "Overview", "Calibration procedure", "(1.1)", "Appendix A"],
    },
}


@pytest.fixture(scope="module")
def word():
    if os.environ.get("DOCXMGR_SKIP_WORD") == "1":
        pytest.skip("DOCXMGR_SKIP_WORD=1")
    if not word_available():
        pytest.skip("无桌面版 Word（CI 托管 runner 不含 Word；需 self-hosted）")
    yield


@pytest.fixture(scope="module")
def built(word, tmp_path_factory):
    """每个示例构建一次（DOCX + PDF），全模块复用。"""
    from docxmgr.cli import main

    outs = {}
    tmp = tmp_path_factory.mktemp("word-render")
    for name in EXPECTED:
        out = tmp / f"{name}.docx"
        rc = main(["--quiet", "-C", str(EXAMPLES / name), "build", "--pdf", "-o", str(out)])
        assert rc == 0, f"{name} build 退出 {rc}"
        outs[name] = out
    return outs


def _pdf_text(pdf: Path) -> str:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    text = "\n".join(page.get_textpage().get_text_range() for page in doc)
    # pdfium 会把全角空格 U+3000 归一为普通空格；断言时忽略空白差异
    return text.replace("\u3000", " ").replace("\r", "")


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_word_render_pages_and_key_text(built, name):
    from docxmgr.render.backend import pdf_page_count

    pdf = built[name].with_suffix(".pdf")
    assert pdf.is_file(), "Word 未导出 PDF"
    n = pdf_page_count(pdf)
    exp = EXPECTED[name]["pages"]
    assert n == exp, f"{name}: {n} 页，期望 {exp}（版式漂移会先反映在页数上）"
    text = _pdf_text(pdf)
    for s in EXPECTED[name]["must_have"]:
        assert s.replace("\u3000", " ") in text, (
            f"{name}: PDF 文本缺少 {s!r}——目录/域/编号可能未更新"
        )


def test_word_updated_toc_and_ref_fields(built):
    """Word 打开后 TablesOfContents.Update() 必须真正刷新：目录含页码、REF 域不是占位文本。"""
    text = _pdf_text(built["acceptance-report"].with_suffix(".pdf"))
    assert "按 F9 更新" not in text, "TOC 域未被 Word 更新"
    assert "错误!未找到引用源" not in text and "Error! Reference source not found" not in text, (
        "有 REF 域未解析"
    )
    # 目录条目形如 "1.2 验收对象 … 2"
    assert "验收对象" in text and "步进响应测试" in text


def test_docx_has_native_math_and_svg(built):
    import zipfile

    z = zipfile.ZipFile(built["acceptance-report"])
    doc = z.read("word/document.xml").decode("utf-8")
    assert "<m:oMath" in doc, "公式不是原生 OMML"
    assert any(n.endswith(".svg") for n in z.namelist()), "未嵌入原生 SVG"
    assert "svgBlip" in doc, "a:blip 上没有 asvg:svgBlip"
    ct = z.read("[Content_Types].xml").decode("utf-8")
    assert "image/svg+xml" in ct
