"""pytest 全局适配：环境里没有 Office / Word / LibreOffice 时怎么跑。

这个包的公式转换依赖桌面版 Microsoft Office 自带的 MML2OMML.XSL（许可原因不随包分发）。
GitHub 托管 runner、Linux、没装 Office 的开发机都没有它——在那里带公式的文档 build 会报
MATH/NO-BACKEND，build / review / verify 类用例成片失败，而那并不是代码有问题（实测：283 条里 61 条）。

处理原则：**断言一条不改，只替换"需要 Office 文件"的那一步**。
- 环境里有 XSL（本机、装了 Office 的 self-hosted runner）：什么都不替换，真实 XSLT 转换。
- 只有 ``find_xsl()`` 找不到 XSL 时才启用桩（LaTeX 原样包进 ``<m:oMath>``）；XSL 在、只是某个公式
  转换失败时照常报 ``MATH/CONVERT-RESIDUE``，**不退到桩**。解析、编号、题注、REF 域、段落结构
  照常走真实代码。报告头明示"公式后端：桩"，CI 日志里看得见。
- 桩管不到的用例：断言真实 OMML 内容的、在子进程里跑真实 CLI 的（test_migratability）、
  需要 Word / LibreOffice 的。它们用 ``office`` / ``word`` / ``libreoffice`` 标记，
  对应后端缺失时 skip——skip 是"未验证"，不是通过（ADR 005）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

from docxmgr.render import backend as render_backend
from docxmgr.render import document as render_document
from docxmgr.render import math as math_mod

_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"

# 先留住真身：测试用它核对"本机默认运行走的是真实转换器"
REAL_MATH_CONVERTER = math_mod.MathConverter
# document.py 按 find_xsl() 的结果决定传不传转换器；桩要生效，它得"找到"一个占位路径（不是真文件）
STUB_XSL = Path("<conftest 桩：本环境没有 Office 的 MML2OMML.XSL>")
stubs_active = False


class StubMathConverter(REAL_MATH_CONVERTER):
    """没有 Office 时的公式转换替身：LaTeX 原样进 ``<m:oMath><m:r><m:t>``。"""

    def __init__(self, xsl: Path | None = None) -> None:
        self.xsl = STUB_XSL
        self._transform = None

    def latex_to_omml(self, latex: str) -> etree._Element:
        om = etree.Element(f"{{{_M_NS}}}oMath")
        run = etree.SubElement(om, f"{{{_M_NS}}}r")
        t = etree.SubElement(run, f"{{{_M_NS}}}t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = latex
        return om

    def has_residue(self, omml: etree._Element) -> str | None:
        return None  # 桩不做转换：LaTeX 的 \\ _ ^ 留在文本里是预期，不是"转换残留"


def xsl_available() -> bool:
    """真去问 find_xsl()（看的是 math 模块里的那个，桩不碰它）。"""
    try:
        return math_mod.find_xsl() is not None
    except Exception:
        return False


def pytest_configure(config) -> None:
    global stubs_active
    if not xsl_available():
        # document.py 在函数体里按模块全局名取 MathConverter / find_xsl，替换模块属性即可生效
        math_mod.MathConverter = StubMathConverter
        render_document.MathConverter = StubMathConverter
        render_document.find_xsl = lambda: STUB_XSL
        stubs_active = True


def pytest_report_header(config) -> str:
    if stubs_active:
        return (
            "公式后端：桩（本环境没有 Office 的 MML2OMML.XSL）——真实 XSLT 转换未验证；"
            "office 标记的用例 skip"
        )
    return "公式后端：真实 MML2OMML.XSL"


def pytest_collection_modifyitems(config, items) -> None:
    missing: dict[str, str] = {
        "office": "需要桌面版 Microsoft Office（公式转换用的 MML2OMML.XSL）；本环境没有 = 未验证",
        "libreoffice": "需要 LibreOffice headless；本环境没有 = 未验证",
    }
    have = {"office": xsl_available(), "libreoffice": render_backend.libreoffice_path() is not None}
    todo = [name for name, ok in have.items() if not ok]
    if not todo:
        return
    for item in items:
        names = {m.name for m in item.iter_markers()}
        for marker in todo:
            if marker in names:
                item.add_marker(pytest.mark.skip(missing[marker]))
