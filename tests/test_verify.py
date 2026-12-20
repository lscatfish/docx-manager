"""verify：三级验收（DOCX 级结构断言 + PDF 级 + --require 语义 + 未验证项）。"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from docxmgr.diagnostics import Collector, Severity
from docxmgr.md.parser import parse_markdown
from docxmgr.project import load_project
from docxmgr.verify import verify_docx

EXAMPLES = Path(__file__).parents[1] / "examples"


def _load(root: Path):
    c = Collector()
    proj = load_project(root, c)
    assert proj is not None
    docs = []
    for part in proj.manifest.parts:
        if part.source and (root / part.source).is_file():
            docs.append(
                (
                    part,
                    parse_markdown(
                        (root / part.source).read_bytes().decode("utf-8"), file=part.source
                    ),
                )
            )
    return proj, docs


@pytest.fixture(scope="module")
def built_examples():
    """两个样例各构建一次（DOCX，不出 PDF，不需 Word）。"""
    from docxmgr.render.document import build_project

    out = {}
    for name in ("acceptance-report", "sensor-calibration"):
        root = EXAMPLES / name
        proj, _docs = _load(root)
        dst = root / "build" / f"{name}.docx"
        if not dst.is_file():
            c = Collector()
            build_project(proj, out_docx=dst, collector=c)
        out[name] = (root, dst)
    return out


def _verify_docx(root: Path, docx: Path):
    proj, docs = _load(root)
    c = Collector()
    verify_docx(docx, proj, docs, c)
    return c


@pytest.mark.parametrize("name", ["acceptance-report", "sensor-calibration"])
def test_verify_docx_clean_on_examples(built_examples, name):
    """两样例 DOCX 级 0 error（TOC 占位为 info 是设计）。"""
    root, docx = built_examples[name]
    c = _verify_docx(root, docx)
    errors = [d.format_text() for d in c.items if d.severity == "error"]
    assert not errors, errors


def test_verify_docx_table_border_reads_cell_borders(built_examples):
    """三线表的线宽在单元格边框上，表级 tblBorders 全 nil 是正常的；不要误报。"""
    root, docx = built_examples["acceptance-report"]
    c = _verify_docx(root, docx)
    assert "DOCX/TABLE-BORDER" not in [d.rule_id for d in c.items]


def test_verify_docx_citation_uses_character_style_not_direct_format(built_examples):
    """引用上标 [1] 经 Citation 字符样式施加；不写直接 vertAlign，不报 DIRECT-FORMAT/TEXT-SUBSCRIPT。"""
    root, docx = built_examples["acceptance-report"]
    c = _verify_docx(root, docx)
    rids = [d.rule_id for d in c.items]
    assert "DOCX/DIRECT-FORMAT" not in rids
    assert "DOCX/TEXT-SUBSCRIPT" not in rids
    z = zipfile.ZipFile(docx)
    doc = z.read("word/document.xml").decode("utf-8")
    assert 'w:rStyle w:val="Citation"' in doc, "引用 run 应带 rStyle=Citation"


def test_verify_docx_keyword_paragraph_uses_style(built_examples):
    """**关键词**：… 段应落 Keywords 样式（曾因 Emph 无 .text 而漏判，变成直接格式 w:b）。"""
    _, docx_path = built_examples["acceptance-report"]
    import docx as docx_mod

    d = docx_mod.Document(str(docx_path))
    kw = [p for p in d.paragraphs if "关键词" in p.text]
    assert kw, "样例应有关键词段"
    assert kw[0].style.style_id == "Keywords", kw[0].style.style_id


def test_verify_docx_omml_count_includes_inline_math_in_tables_and_quotes(built_examples):
    """OMML 计数 = 显示公式 + 行内公式（含表格单元格与引用块里的）。"""
    root, docx = built_examples["sensor-calibration"]
    c = _verify_docx(root, docx)
    assert "DOCX/OMML-COUNT" not in [d.rule_id for d in c.items]


def test_verify_toc_placeholder_is_info_not_error(built_examples):
    root, docx = built_examples["acceptance-report"]
    c = _verify_docx(root, docx)
    toc = [d for d in c.items if d.rule_id == "DOCX/TOC-FIELD"]
    assert toc and all(d.severity == "info" for d in toc)


def test_verify_detects_broken_table(tmp_path: Path):
    """反样：把三线表的顶线改成 3 磅，应报 TABLE-BORDER。"""
    root = EXAMPLES / "acceptance-report"
    proj, docs = _load(root)
    from docxmgr.render.document import build_project

    out = tmp_path / "x.docx"
    build_project(proj, out_docx=out, collector=Collector())

    z = zipfile.ZipFile(out)
    doc = z.read("word/document.xml").decode("utf-8")
    broken = doc.replace('<w:top w:val="single" w:sz="12"', '<w:top w:val="single" w:sz="24"', 1)
    assert broken != doc, "应能找到顶线 sz=12"
    out2 = tmp_path / "broken.docx"
    with zipfile.ZipFile(out2, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in z.infolist():
            data = (
                broken.encode("utf-8")
                if item.filename == "word/document.xml"
                else z.read(item.filename)
            )
            zo.writestr(item, data)
    c = Collector()
    verify_docx(out2, proj, docs, c)
    assert "DOCX/TABLE-BORDER" in [d.rule_id for d in c.items]


def test_verify_cli_reports_unverified_and_require(tmp_path: Path, capsys):
    """CLI：默认不出 pdf 级 → 未验证项列出；--require pdf 失败；--levels 拼错退出 3。"""
    from tests.test_cli_and_project import _run as run
    from tests.test_cli_and_project import init_project

    init_project(tmp_path, title="报告")
    assert run(["--quiet", "-C", str(tmp_path), "build"]) == 0
    rc = run(["-C", str(tmp_path), "verify"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "pdf 级" in out and "未验证" in out
    assert run(["-C", str(tmp_path), "verify", "--require", "pdf:word"]) == 1
    assert run(["-C", str(tmp_path), "verify", "--levels", "nope"]) == 3


def test_every_verify_diagnostic_has_a_location(built_examples):
    """任务书过关标准"错误有位置"同样适用于产物级。以前 verify.py 从不构造 Location——
    21 条规则的诊断全是 <no location>；lint 侧的位置元测试覆盖不到这里。"""
    from docxmgr.verify import verify_docx

    for name, (root, docx) in built_examples.items():
        proj, docs = _load(root)
        c = Collector()
        verify_docx(docx, proj, docs, c)
        assert c.items, "示例应至少产出 TOC 占位与页数两条"
        noloc = [
            d.rule_id
            for d in c.items
            if d.location is None or not str(d.location) or str(d.location) == "<no location>"
        ]
        assert not noloc, f"{name}: 这些 verify 诊断没有位置：{noloc}"
        # DOCX 级坐标是部件 + xpath，不是源稿的 file:line
        for d in c.items:
            if d.rule_id.startswith("DOCX/"):
                assert d.location.part and d.location.file is None, d.format_text()


def test_diagnostics_sort_source_then_docx_then_pdf():
    """三级验收的顺序：source（file:line）→ docx（part#xpath）→ pdf（page）。
    以前 part 与 page 是两个独立维度，PDF 的 part 为空排最前，pdf:page1 跑到 docx 前面。"""
    from docxmgr.diagnostics import Diagnostic, Location

    c = Collector()
    c.add(Diagnostic("PDF/PAGE-COUNT", Severity.INFO, "p", location=Location(page=1)))
    c.add(
        Diagnostic(
            "DOCX/TOC-FIELD",
            Severity.INFO,
            "d",
            location=Location(part="word/document.xml", xpath="//x"),
        )
    )
    c.add(Diagnostic("CFG/SCHEMA", Severity.ERROR, "n", location=None))
    c.add(Diagnostic("MD/TAB", Severity.WARN, "s", location=Location(file="a.md", line=3)))
    order = [d.rule_id for d in c.sorted()]
    assert order == ["MD/TAB", "DOCX/TOC-FIELD", "PDF/PAGE-COUNT", "CFG/SCHEMA"], order
