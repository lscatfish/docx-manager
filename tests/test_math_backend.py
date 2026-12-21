"""公式后端与 Office 的关系：惰性——没有公式的文档在没有 Office 的机器上必须能构建。

背景：公式转换依赖 Office 自带的 MML2OMML.XSL。以前每次 build 一上来就构造转换器，找不到 XSL 整份
构建就失败；现在只有文档里真有公式才去找 XSL（render/document.py 的 ``_has_math``）。
另有一条测试核对"本机默认运行走的是真实转换器"——tests/conftest.py 的桩只在找不到 XSL 时启用。
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

import conftest
from docxmgr.cli import main
from docxmgr.render import document as render_document
from docxmgr.render import math as math_mod
from helpers import init_project

FORMULA_FREE_BODY = """# 设备概述 {#sec:overview}

本章不含公式：用来验证没有 Office 的机器也能构建没有公式的文档。

## 验收范围 {#sec:scope}

验收范围见[@tab:scope]，评定依据为验收大纲。

| 序号 | 验收项目 | 范围 | 依据 |
|:---:|:---|:---|:---|
| 1 | 外观检查 | 整机 | 验收大纲 |
: 验收范围 {#tab:scope}
"""


def _no_xsl(monkeypatch) -> None:
    """模拟没装 Office。document.py 与 math.py 各自绑定了 find_xsl 这个名字，两处都要换；
    conftest 的桩在有的环境里把 document 那份换成了占位路径，这里一律压回 None。"""
    monkeypatch.setattr(render_document, "find_xsl", lambda: None)
    monkeypatch.setattr(math_mod, "find_xsl", lambda: None)


def _docx(project: Path) -> Path:
    return next((project / "build").glob("*.docx"))


def _document_xml(project: Path) -> str:
    with zipfile.ZipFile(_docx(project)) as z:
        return z.read("word/document.xml").decode("utf-8")


@pytest.mark.skipif(
    not conftest.xsl_available(), reason="本环境没有 Office 的 MML2OMML.XSL：默认运行只能是桩"
)
def test_default_run_uses_real_math_converter_when_xsl_exists(tmp_path: Path, capsys):
    """桩只在 find_xsl() 找不到 XSL 时启用：本机有 Office 时，默认测试集必须走真实 XSLT。"""
    assert render_document.MathConverter is conftest.REAL_MATH_CONVERTER
    assert render_document.find_xsl is math_mod.find_xsl
    assert not conftest.stubs_active
    # 功能上也验一遍：真实转换器把 \frac 转成 <m:f>；桩只会把 LaTeX 原样放进 <m:t>
    proj = init_project(tmp_path)
    assert main(["-C", str(proj), "build"]) == 0, capsys.readouterr().out
    xml = _document_xml(proj)
    assert re.search(r"<m:f[ >]", xml), "分数没有被转成 m:f"
    assert "\\frac" not in xml


def test_math_converter_is_lazy(monkeypatch):
    """MathConverter() 不找 XSL、不读盘、不失败；第一次真正转换才找，找不到才抛，找到后只找一次。"""
    calls = []
    monkeypatch.setattr(math_mod, "find_xsl", lambda: calls.append(1) or None)
    conv = (
        conftest.REAL_MATH_CONVERTER()
    )  # 不抛（用真身：没有 Office 的环境里 math 模块里绑的是桩）
    assert calls == []
    with pytest.raises(math_mod.MathBackendError, match=r"MML2OMML\.XSL"):
        conv.latex_to_omml("x")
    assert calls == [1]
    # 显式传入 xsl 则根本不去找；文件不可用时说清是哪个文件
    explicit = conftest.REAL_MATH_CONVERTER(Path("<not a real file>"))
    with pytest.raises(math_mod.MathBackendError, match="不可用"):
        explicit.latex_to_omml("x")
    assert calls == [1]


def test_build_without_xsl_formula_free_document_succeeds(tmp_path: Path, monkeypatch, capsys):
    """没装 Office 的机器：没有公式的文档照样能构建，且不报 MATH/NO-BACKEND。"""
    proj = init_project(tmp_path)
    (proj / "body" / "01_overview.md").write_text(FORMULA_FREE_BODY, encoding="utf-8", newline="\n")
    _no_xsl(monkeypatch)
    rc = main(["-C", str(proj), "build"])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "MATH/NO-BACKEND" not in out.out + out.err
    assert "验收范围" in _document_xml(proj)


def test_build_without_xsl_document_with_math_reports_with_location_and_keeps_artifact(
    tmp_path: Path, monkeypatch, capsys
):
    """没装 Office 的机器：有公式才报 MATH/NO-BACKEND——带位置、建议可执行，且不覆盖上一次的产物（H9）。"""
    proj = init_project(tmp_path)
    assert main(["-C", str(proj), "build"]) == 0, capsys.readouterr().out
    good = _docx(proj).read_bytes()
    assert good
    _no_xsl(monkeypatch)
    assert main(["-C", str(proj), "build"]) == 1
    text = capsys.readouterr()
    text = text.out + text.err
    reported = [ln for ln in text.splitlines() if "MATH/NO-BACKEND" in ln]
    assert reported, text
    # 逐条诊断带位置：独立公式与行内公式都在骨架的 body/01_overview.md 里
    located = [ln for ln in reported if re.search(r"body[/\\]01_overview\.md:\d+", ln)]
    assert len(located) >= 2, reported
    # 环境级那条把"怎么修"说清楚
    assert "DOCXMGR_MML2OMML_XSL" in text and "Office" in text
    # 失败不覆盖上一次的有效产物
    assert _docx(proj).read_bytes() == good
