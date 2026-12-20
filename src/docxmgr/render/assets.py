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
    """把 Figure 的相对路径解析到项目内；越界/缺失/远程/LFS 指针都报规则。"""
    src = f.src_path
    if "://" in src or src.startswith("data:"):
        ctx.collector.add(
            Diagnostic(
                "ASSET/REMOTE-URL",
                get("ASSET/REMOTE-URL").default,
                f"不下载远程图片：{src}",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None, None
    base = ctx.part_dir
    p = (base / src).resolve()
    try:
        p.relative_to(ctx.project_root.resolve())
    except ValueError:
        ctx.collector.add(
            Diagnostic(
                "ASSET/OUTSIDE-ROOT",
                get("ASSET/OUTSIDE-ROOT").default,
                f"图片越出项目根：{src}",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None, None
    if not p.is_file():
        ctx.collector.add(
            Diagnostic(
                "ASSET/MISSING",
                get("ASSET/MISSING").default,
                f"图片文件不存在：{src}",
                expected=f"存在 {p.relative_to(ctx.project_root)}",
                suggestion="补文件或 git lfs pull",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None, None
    if p.suffix.lower() not in IMG_EXT:
        ctx.collector.add(
            Diagnostic(
                "ASSET/UNSUPPORTED-FORMAT",
                get("ASSET/UNSUPPORTED-FORMAT").default,
                f"不支持的图片格式：{p.suffix}",
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
        return None, None
    with timed(getattr(ctx, "timings", None), "assets"):
        data = p.read_bytes()
    if len(data) < 400 and LFS_POINTER.match(data):
        m = re.search(rb"oid sha256:([0-9a-f]{64})", data)
        oid = m.group(1).decode() if m else "?"
        ctx.collector.add(
            Diagnostic(
                "ASSET/LFS-POINTER",
                get("ASSET/LFS-POINTER").default,
                f"文件是 Git LFS 指针而非本体：{src}",
                expected="真实图片内容",
                suggestion=f'git lfs pull --include="{p.relative_to(ctx.project_root).as_posix()}"  （oid sha256:{oid[:12]}…）',
                location=Location(file=f.src.file, line=f.src.line_start),
            )
        )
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
        png = _svg_to_png(ctx, path, data, f)
        if png is None:
            return None
        return Payload(kind="svg", data=data, svg=data, png=png)
    kind = "png" if path.suffix.lower() == ".png" else "jpeg"
    return Payload(kind=kind, data=data)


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
