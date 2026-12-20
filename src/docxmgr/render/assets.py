"""资产解析与图片载荷：路径归一、存在性、SVG 安全、PNG 后备转换。"""

from __future__ import annotations

import hashlib
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import rules_builtin  # noqa: F401
from ..assets import IMG_EXT, LFS_POINTER, UNSAFE_SVG  # 单一来源：常量定义在对账层
from ..diagnostics import Diagnostic, Location
from ..rules import get
from ..timing import timed


@dataclass
class Payload:
    kind: str  # "png" | "jpeg" | "svg"
    data: bytes
    svg: bytes | None = None
    png: bytes | None = None


def resolve_asset(ctx, f) -> tuple[Path | None, bytes | None]:
    """把 Figure 的相对路径解析到项目内，读出字节；拿不到就返回 (None, None)，**不发诊断**。

    资产事实类规则（REMOTE-URL / OUTSIDE-ROOT / MISSING / UNSUPPORTED-FORMAT / LFS-POINTER）统一由
    src/docxmgr/assets.py 的 check_assets 报——它不构建也能跑，诊断更完整（asset ID、预期类别、
    按项目 .gitattributes 决定是否建议 git lfs pull）。build_project 在渲染前已经跑过它；
    以前这里也报一遍，verify --build 里同一张图会出现两条一模一样的 LFS-POINTER。
    这里只报转换时才知道的：SVG-UNSAFE / SVG-EXTERNAL / CONVERTER-MISSING / CONVERT-FAILED。
    """
    src = f.src_path
    if "://" in src or src.startswith("data:"):
        return None, None
    # 路径解析与对账层共用同一个函数：各写一份时 path_base="root" 会让图在这里被静默丢掉
    from ..assets import src_to_path

    p = src_to_path(
        src,
        ctx.part_dir,
        ctx.project_root,
        getattr(ctx, "path_base", "file"),
        (ctx.project_root / ctx.assets_root) if getattr(ctx, "assets_root", None) else None,
    )
    try:
        p.relative_to(ctx.project_root.resolve())
    except ValueError:
        return None, None
    if not p.is_file() or p.suffix.lower() not in IMG_EXT:
        return None, None
    with timed(getattr(ctx, "timings", None), "assets"):
        data = p.read_bytes()
    if len(data) < 400 and LFS_POINTER.match(data):
        return None, None
    return p, data


def image_payload(ctx, f, path: Path, data: bytes) -> Payload | None:
    """返回可插入的图片载荷；SVG 做安全体检并生成 PNG 后备。"""
    # SVG→PNG 转换是素材段最贵的一步（resvg）；体检本身很便宜，一起计入即可
    with timed(getattr(ctx, "timings", None), "assets"):
        return _image_payload(ctx, f, path, data)


def _image_payload(ctx, f, path: Path, data: bytes) -> Payload | None:
    if path.suffix.lower() == ".svg":
        # SVG 安全 / 外链的诊断归对账层（读字节即可判，lint / assets check 就该报——以前只在
        # 这里报，预检对不安全的 SVG 是假绿）。渲染层只负责不把不安全的东西嵌进去。
        if UNSAFE_SVG.search(data):
            return None
        # 渲染层尊重清单（以前一处都不读）：
        #   fallback = "<asset ID>" —— 项目预先审过的 PNG 后备（任务书："经批准高分辨率 PNG 或
        #     其他后备"），声明了就用它，不自动转；自动转的字体/箭头可能不对。
        #   embed = "png" —— 只嵌 PNG，不写 asvg:svgBlip（兼容 WPS / 旧版 Word）。
        # 缺失的 fallback 由对账层报 ASSET/MISSING，这里拿不到文件就不动用。
        entry = getattr(ctx, "assets", None)
        entry = entry.by_path.get(_rel_for_ctx(ctx, path)) if entry is not None else None
        png = _approved_fallback(ctx, entry)
        if png is None:
            png = _svg_to_png(ctx, path, data, f)
        if png is None:
            return None
        if entry is not None and entry.embed == "png":
            return Payload(kind="png", data=png)
        return Payload(kind="svg", data=data, svg=data, png=png)
    kind = "png" if path.suffix.lower() == ".png" else "jpeg"
    return Payload(kind=kind, data=data)


def _approved_fallback(ctx, entry) -> bytes | None:
    """清单为这张 SVG 指定的 PNG 后备（fallback = "<asset ID>"）；没声明、或文件不在就返回 None。"""
    if entry is None or not entry.fallback or ctx.assets is None:
        return None
    target = next((e for e in ctx.assets.entries if e.id == entry.fallback), None)
    if target is None:
        return None  # 指向不存在的 ID：清单语义层已报 ASSET/UNKNOWN-ID
    p = ctx.project_root / target.path
    if not p.is_file():
        return None  # 对账层已报 ASSET/MISSING
    with timed(getattr(ctx, "timings", None), "assets"):
        return p.read_bytes()


def _rel_for_ctx(ctx, path: Path) -> str:
    """图片相对项目根的路径（正斜杠）——资源清单 by_path 的键。"""
    try:
        return path.resolve().relative_to(ctx.project_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


SVG_ROOT = re.compile(rb"<svg\b([^>]*)>", re.S)
_PX_PER = {
    "": 1.0,
    "px": 1.0,
    "mm": 96 / 25.4,
    "cm": 96 / 2.54,
    "in": 96.0,
    "pt": 96 / 72,
    "pc": 16.0,
    "em": 16.0,
}


def svg_intrinsic_px(svg: bytes) -> tuple[float, float] | None:
    """SVG 的固有像素尺寸：根元素 width/height（像素或物理单位，96 dpi）→ 否则 viewBox → 否则 None。

    Inkscape / Visio 导出的 SVG 常写 width="168mm"：resvg 直接报 "invalid size"（真实项目 7 张图），
    以前 PNG 后备又一律按 1600px 宽转，默认显示尺寸全乱。
    """
    m = SVG_ROOT.search(svg)
    if not m:
        return None
    attrs = m.group(1)

    def _num(name: str) -> tuple[float, str] | None:
        a = re.search(name.encode() + rb'\s*=\s*"\s*([-+]?\d*\.?\d+)\s*([a-zA-Z%]*)"', attrs)
        if not a:
            return None
        v = float(a.group(1))
        unit = a.group(2).decode("ascii")  # bytes 模式的 group 是 bytes：先解码再查表 / 比较
        if v <= 0 or unit == "%":
            return None
        return v, unit

    w, h = _num("width"), _num("height")
    if w and h:
        return w[0] * _PX_PER.get(w[1], 1.0), h[0] * _PX_PER.get(h[1], 1.0)
    vb = re.search(rb'viewBox\s*=\s*"\s*([-\d.]+)[ ,]+([-\d.]+)[ ,]+([-\d.]+)[ ,]+([-\d.]+)', attrs)
    if vb:
        vw, vh = float(vb.group(3)), float(vb.group(4))
        if w and vw > 0:  # 只有 width：按 viewBox 的宽高比
            return w[0] * _PX_PER.get(w[1], 1.0), w[0] * _PX_PER.get(w[1], 1.0) * vh / vw
        return vw, vh
    return None


def _normalize_svg_size(svg: bytes, intrinsic: tuple[float, float] | None) -> bytes:
    """把根元素上带物理单位的 width/height 换成像素值（只动根标签，不改内容）。

    resvg 不认 width="168mm"（报 "SVG has an invalid size"，传 width= 参数也救不了）；
    归一化成像素或只留 viewBox 就能转——实测。缓存键仍是原 svg 的 sha：同一张图只归一化一次。
    """
    if not intrinsic:
        return svg
    m = SVG_ROOT.search(svg)
    if not m:
        return svg

    def _fix(mm):
        name, val, unit_b = mm.group(1), mm.group(2), mm.group(3)
        unit = unit_b.decode("ascii")  # bytes 模式的 group 是 bytes：解码后再比较 / 查表
        if unit in ("", "px"):
            return mm.group(0)
        px = float(val) * _PX_PER.get(unit, 1.0)
        return name + b'="' + f"{px:.2f}".encode() + b'"'

    tag = re.sub(
        rb'(width|height)\s*=\s*"\s*([-+]?\d*\.?\d+)\s*([a-zA-Z%]*)"', _fix, m.group(0), count=2
    )
    return svg[: m.start()] + tag + svg[m.end() :]


def _raster_dpi(ctx) -> int:
    """profile [assets.svg].raster_min_dpi（默认 300）。以前渲染层不读它——profile 里写了不生效。"""
    try:
        v = int(
            ((getattr(ctx, "profile", None).data if getattr(ctx, "profile", None) else {}) or {})
            .get("assets", {})
            .get("svg", {})
            .get("raster_min_dpi")
            or 300
        )
    except Exception:
        v = 300
    return max(96, v)


def _svg_to_png(ctx, path: Path, svg: bytes, f) -> bytes | None:
    """resvg-py 转换；缓存键 = sha256(svg) + 宽度。转换器缺失报 ASSET/CONVERTER-MISSING。

    宽度 = 固有像素 × raster_min_dpi / 96，保证后备图在显示尺寸下够清晰；拿不到固有尺寸时退回 1600px。
    """
    try:
        import resvg_py
    except ImportError:
        ctx.collector.add(
            Diagnostic(
                "ASSET/CONVERTER-MISSING",
                get("ASSET/CONVERTER-MISSING").default,
                f"缺少 SVG 转换器，无法生成 PNG 后备：{path.name}",
                suggestion="安装可选依赖 docx-manager[svg]（resvg-py）；仓库开发环境用 uv sync --extra svg",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None
    cache_dir = Path(tempfile.gettempdir()) / "docxmgr-svg-cache"
    cache_dir.mkdir(exist_ok=True)
    dpi = _raster_dpi(ctx)
    key = hashlib.sha256(svg + f"@{dpi}".encode()).hexdigest()[:24]
    cache = cache_dir / f"{key}.png"
    if cache.is_file():
        return cache.read_bytes()
    target_w = 1600
    try:
        intrinsic = svg_intrinsic_px(svg)
        if intrinsic:
            target_w = max(1, round(intrinsic[0] * dpi / 96))
    except Exception:
        intrinsic = None
    try:
        png_bytes = bytes(
            resvg_py.svg_to_bytes(
                svg_string=_normalize_svg_size(svg, intrinsic).decode("utf-8"),
                width=target_w,
                background="white",
            )
        )
    except Exception as exc:
        ctx.collector.add(
            Diagnostic(
                "ASSET/CONVERT-FAILED",
                get("ASSET/CONVERT-FAILED").default,
                f"SVG 转换失败：{type(exc).__name__}: {exc}",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None
    cache.write_bytes(png_bytes)
    return png_bytes
