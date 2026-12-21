"""公式链：LaTeX → MathML（latex2mathml）→ OMML（Office MML2OMML.XSL）。ADR 003。

后端发现顺序（任一可用即可，无后端即构建失败并明确告知）：
1. 本机 Office 的 ``MML2OMML.XSL``（Office 安装目录 / 注册表 App Paths / 常见路径）；
2. 包内若将来随附（当前不含，避免许可问题）。
pandoc 批量兜底在 ``docxmgr.render.math_pandoc``（阶段 2 后期按需启用）。

本模块只做转换，不读写文件（XSL 路径由调用方传入或 ``find_xsl()`` 发现）。
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

from lxml import etree

_MML_NS = "http://www.w3.org/1998/Math/MathML"


class MathBackendError(RuntimeError):
    """无可用公式后端。"""


def find_xsl() -> Path | None:
    """发现 Office 自带的 MML2OMML.XSL。不硬编码单一版本路径；按优先级尝试。"""
    candidates: list[Path] = []
    env = os.environ.get("DOCXMGR_MML2OMML_XSL")
    if env:
        candidates.append(Path(env))
    # 注册表 App Paths\WINWORD.EXE → 同目录 ../Office16/MML2OMML.XSL
    # winreg 是 Windows 专属模块：必须延迟导入。以前写在模块顶层，Linux / macOS 上
    # `import docxmgr.cli` 直接 ModuleNotFoundError——装得上、用不了。
    if sys.platform == "win32":
        import winreg

        for key in (
            r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe",
            r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe",
        ):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key.split("\\", 1)[1]) as k:
                    exe = Path(winreg.QueryValue(k, None))
                    if exe.exists():
                        for up in (exe.parent, exe.parent.parent):
                            candidates.append(up / "MML2OMML.XSL")
            except OSError:
                pass
    for base in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft Office",  # noqa: SIM112
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Office",  # noqa: SIM112
    ):
        if base.exists():
            candidates += sorted(base.rglob("MML2OMML.XSL"), reverse=True)
    for c in candidates:
        if c.is_file() and c.stat().st_size > 10_000:
            return c
    return None


NO_XSL_MESSAGE = (
    "公式转换依赖 Microsoft Office 自带的 MML2OMML.XSL（许可原因不随本包分发），本机没有找到。"
    "在装有 Office 的机器上构建；或把该文件复制过来（通常在 Office 安装目录的 root\\Office16\\ 下），"
    "再设置环境变量 DOCXMGR_MML2OMML_XSL 指向它。"
)


class MathConverter:
    """线程内缓存 XSLT；一个实例对应一个 XSL。

    惰性：构造时不找 XSL、不读盘、不失败——查找与解析推迟到第一次真正转换公式。
    所以没有公式的文档在没装 Office 的机器上照样能构建；有公式而找不到 XSL 时，
    第一次转换才抛 ``MathBackendError``。显式传入 ``xsl`` 则固定用它。
    """

    def __init__(self, xsl: Path | None = None) -> None:
        self.xsl: Path | None = xsl  # None：还没查找，第一次转换时再找
        self._transform: etree.XSLT | None = None
        self._searched = xsl is not None

    @staticmethod
    def available() -> bool:
        return find_xsl() is not None

    def _xslt(self) -> etree.XSLT:
        if self._transform is None:
            if not self._searched:
                self.xsl = find_xsl()
                self._searched = True
            if self.xsl is None:
                raise MathBackendError(NO_XSL_MESSAGE)
            try:
                self._transform = etree.XSLT(etree.parse(str(self.xsl)))
            except (OSError, etree.LxmlError) as exc:
                # 文件不存在 / 不是合法 XSL：说清是哪个文件，而不是让 lxml 的异常往下冒
                raise MathBackendError(f"公式后端的 XSL 不可用（{self.xsl}）：{exc}") from exc
        return self._transform

    def latex_to_mathml(self, latex: str) -> etree._Element:
        from latex2mathml.converter import convert

        return etree.fromstring(convert(latex).encode("utf-8"))

    def latex_to_omml(self, latex: str) -> etree._Element:
        """返回 ``<m:oMath>`` 元素（可直接 append 到 w:p）。"""
        mml = self.latex_to_mathml(latex)
        out = self._xslt()(mml).getroot()
        # XSL 输出可能是 m:oMath 或 m:oMathPara；统一取 oMath
        if etree.QName(out).localname == "oMathPara":
            out = out.find("{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath")
        if etree.QName(out).localname != "oMath":
            raise MathBackendError(f"XSL 输出不是 m:oMath：{etree.QName(out).localname}")
        return out

    def has_residue(self, omml: etree._Element) -> str | None:
        """转换残留检查：OMML 文本里不应还有 LaTeX 控制序列/定界符。返回残留片段或 None。"""
        text = "".join(omml.itertext())
        for ch in ("\\", "$", "_", "^", "{", "}"):
            if ch in text:
                return text[max(0, text.index(ch) - 10) : text.index(ch) + 10]
        return None

    def pandoc_available(self) -> bool:
        return shutil.which("pandoc") is not None


def omml_to_string(omml: etree._Element) -> str:
    return etree.tostring(omml, encoding="unicode")


def _unused(*_: Any) -> None:  # pragma: no cover
    return None
