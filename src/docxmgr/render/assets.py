"""资产解析与图片载荷：路径归一、存在性、SVG 安全、PNG 后备转换。"""

from __future__ import annotations

import hashlib
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import rules_builtin  # noqa: F401
from ..diagnostics import Diagnostic, Location
from ..rules import get
from ..timing import timed

LFS_POINTER = re.compile(rb"^version https://git-lfs\.github\.com/spec/v1\s*$", re.M)
UNSAFE_SVG = re.compile(rb"<script\b|\son[a-z]+\s*=|<foreignObject\b|javascript:|<!ENTITY", re.I)
EXTERNAL_SVG = re.compile(
    rb"<(?:image|font|style)\b[^>]*(?:href|xlink:href)\s*=\s*[\"']https?://|<!DOCTYPE", re.I
)
IMG_EXT = {".png", ".jpg", ".jpeg", ".svg"}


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
    base = ctx.part_dir
    p = (base / src).resolve()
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
        if UNSAFE_SVG.search(data):
            ctx.collector.add(
                Diagnostic(
                    "ASSET/SVG-UNSAFE",
                    get("ASSET/SVG-UNSAFE").default,
                    f"SVG 含脚本/事件/外部实体：{path.name}",
                    location=Location(file=f.src.file, line=f.src.line_start),
                )
            )
            return None
        if EXTERNAL_SVG.search(data):
            ctx.collector.add(
                Diagnostic(
                    "ASSET/SVG-EXTERNAL",
                    get("ASSET/SVG-EXTERNAL").default,
                    f"SVG 引用外部资源/DOCTYPE：{path.name}",
                    location=Location(file=f.src.file, line=f.src.line_start),
                )
            )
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


def _svg_to_png(ctx, path: Path, svg: bytes, f) -> bytes | None:
    """resvg-py 转换；缓存键 = sha256(svg) + 宽度。转换器缺失报 ASSET/CONVERTER-MISSING。"""
    try:
        import resvg_py
    except ImportError:
        ctx.collector.add(
            Diagnostic(
                "ASSET/CONVERTER-MISSING",
                get("ASSET/CONVERTER-MISSING").default,
                f"缺少 SVG 转换器，无法生成 PNG 后备：{path.name}",
                suggestion="uv sync --extra svg（resvg-py）",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None
    cache_dir = Path(tempfile.gettempdir()) / "docxmgr-svg-cache"
    cache_dir.mkdir(exist_ok=True)
    key = hashlib.sha256(svg).hexdigest()[:24]
    cache = cache_dir / f"{key}.png"
    if cache.is_file():
        return cache.read_bytes()
    try:
        png_bytes = bytes(
            resvg_py.svg_to_bytes(svg_string=svg.decode("utf-8"), width=1600, background="white")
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
