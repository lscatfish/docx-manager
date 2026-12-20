"""SVG 固有尺寸：根元素的 width/height 可能是像素、物理单位（mm/cm/in/pt，Inkscape/Visio 导出常见）、或缺失。

以前 PNG 后备一律按 width=1600 转：resvg 对带单位的 width="168mm" 直接报 "invalid size"（真实项目 7 张图），
且默认显示尺寸全变成 1600px 宽。现在：按根元素算固有像素 → PNG 按 raster_min_dpi 转。
"""

from __future__ import annotations

import io
import re
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project

SVG_MM = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="168mm" height="90mm" viewBox="0 0 1680 900">'
    '<rect x="0" y="0" width="1680" height="900" fill="#345"/></svg>'
)
SVG_VIEWBOX_ONLY = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200"><rect width="400" height="200" fill="#345"/></svg>'
SVG_PX = '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="120" viewBox="0 0 300 120"><rect width="300" height="120" fill="#345"/></svg>'


def _svg_intrinsic(src: str) -> tuple[float, float] | None:
    from docxmgr.render.assets import svg_intrinsic_px

    return svg_intrinsic_px(src.encode("utf-8"))


def test_intrinsic_px_from_px_mm_cm_and_viewbox():
    assert _svg_intrinsic(SVG_PX) == (300.0, 120.0)
    w, h = _svg_intrinsic(SVG_MM)  # 168mm @96dpi = 635.9px
    assert abs(w - 168 / 25.4 * 96) < 0.1 and abs(h - 90 / 25.4 * 96) < 0.1
    assert _svg_intrinsic(SVG_VIEWBOX_ONLY) == (400.0, 200.0)
    assert _svg_intrinsic('<svg xmlns="http://www.w3.org/2000/svg"/>') is None


@pytest.mark.skipif(
    not __import__("importlib").util.find_spec("resvg_py"),
    reason="需要可选依赖 resvg-py（uv sync --extra svg）",
)
def test_build_converts_svg_with_physical_units(tmp_path: Path):
    """以前：ASSET/CONVERT-FAILED "invalid size"。现在：转得出，且 DOCX 里有 PNG 后备。"""
    root = init_project(tmp_path, title="物理单位")
    (root / "assets" / "sample.svg").write_text(SVG_MM, encoding="utf-8", newline="\n")
    at = (root / "assets.toml").read_text(encoding="utf-8")
    import hashlib

    sha = hashlib.sha256((root / "assets" / "sample.svg").read_bytes()).hexdigest()
    at = re.sub(r'sha256 = "[0-9a-f]+"', f'sha256 = "{sha}"', at)
    (root / "assets.toml").write_text(at, encoding="utf-8", newline="\n")
    assert _run(["-C", str(root), "build"]) == 0
    z = zipfile.ZipFile(next((root / "build").glob("*.docx")))
    pngs = [n for n in z.namelist() if n.startswith("word/media/") and n.endswith(".png")]
    assert pngs, "没有 PNG 后备"
    from PIL import Image

    w, h = Image.open(io.BytesIO(z.read(pngs[0]))).size
    # 168mm 宽在 raster_min_dpi=300 下 ≈ 1984px；至少要 ≥ 固有像素（636px）
    assert w >= 630 and abs(w / h - 1680 / 900) < 0.01, (w, h)
