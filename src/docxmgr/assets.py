"""资产检查：资源清单 ↔ 磁盘 ↔ Markdown 三方对账（任务书 §5 图片、二进制与原始数据）。

三样事实，两两核对：
- 清单 assets.toml 登记了什么（稳定 asset ID → 路径/类型/哈希/许可）
- 磁盘上那些路径实际是什么（不存在 / LFS 指针 / 内容类型 / 哈希）
- Markdown 实际引用了哪些图片（按解析出的 Figure，不按正则扫文本）

原则（brief.md:85）：
- LFS 本体没拉下来时往往只有指针——必须报 **asset ID、路径、预期类别和最小补拉建议**；
  不给"文件存在"就算通过，也不塞占位图后交付。
- 默认只用本地：不 clone、不拉全库、不联网。
- "文件存在"与"文件是本体"是两件事：指针文件也存在。

与渲染层（render/assets.py）的分工：那边在构建时逐图解析、转换；这里是**不构建也能跑**的
整清单对账，供 lint 与 `docxmgr assets check/list` 共用。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config.datafiles import AssetEntry
from .diagnostics import Collector, Diagnostic, Location
from .md.model import Figure, FigureGroup
from .rules import get

# ---- 内容类型：按魔数判定，不信扩展名 ----
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
SVG_HINT = re.compile(rb"<svg[\s>]", re.I)
SVG_LEAD = re.compile(rb"^\s*(<\?xml|<!--|<!DOCTYPE|<svg)", re.I)
LFS_POINTER = re.compile(rb"^version https://git-lfs\.github\.com/spec/v1\s*$", re.M)
LFS_OID = re.compile(rb"^oid sha256:([0-9a-f]{64})$", re.M)
LFS_SIZE = re.compile(rb"^size (\d+)$", re.M)
# SVG 文字依赖的字体：font-family="A, B, C" 或 style="font-family: A, B"（属性与样式两种写法都收）
# 两种写法分开收，否则 'SimHei', sans-serif 会在第一个引号处被截断只剩 SimHei：
#   font-family="A, B"            → 值被双引号包着，内部允许单引号
#   style="font-family:'A', B;…"  → 到分号或 style 的结束引号为止
SVG_FONT_FAMILY = re.compile(rb"""font-family\s*=\s*"([^"]+)"|font-family\s*:\s*([^;"]+)""", re.I)
GENERIC_FAMILIES = {
    "serif",
    "sans-serif",
    "monospace",
    "cursive",
    "fantasy",
    "system-ui",
    "inherit",
}

MEDIA_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
}
IMG_EXT = frozenset(MEDIA_BY_EXT)  # 支持的图片扩展名：对账层与渲染层共用一份，免得各自漂移
UNSAFE_SVG = re.compile(rb"<script\b|\son[a-z]+\s*=|<foreignObject\b|javascript:|<!ENTITY", re.I)
EXTERNAL_SVG = re.compile(
    rb"<(?:image|font|style)\b[^>]*(?:href|xlink:href)\s*=\s*[\"']https?://|<!DOCTYPE", re.I
)
DEFAULT_MIN_DPI = 150  # profile 没配 [assets.raster].min_dpi 时的默认：印刷常用下限


def sniff(data: bytes, suffix: str) -> str | None:
    """按内容判定媒体类型；判断不出返回 None（不回退到扩展名——那正是要核对的）。"""
    if data[:8] == PNG_MAGIC:
        return "image/png"
    if data[:3] == JPEG_MAGIC:
        return "image/jpeg"
    if SVG_LEAD.match(data[:512]) and (SVG_HINT.search(data[:8192]) or suffix.lower() == ".svg"):
        return "image/svg+xml"
    return None


def png_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] != PNG_MAGIC or len(data) < 24:
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """读 SOF 段取 JPEG 尺寸；读不出返回 None。"""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = int.from_bytes(data[i + 2 : i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[i + 7 : i + 9], "big"), int.from_bytes(
                data[i + 5 : i + 7], "big"
            )
        if seg_len < 2:
            return None
        i += 2 + seg_len
    return None


def svg_font_families(data: bytes) -> list[tuple[str, ...]]:
    """SVG 里每个 font-family 声明的**整条回退链**（按顺序，去掉引号）。没有 <text>/<tspan> 的图返回空。

    返回链而不是只返回首选：样例写的是 "SimSun, 宋体, serif"——模板里登记的是中文名"宋体"，
    同一个字体的中英文名不同。只有整条链在项目模板里一个都找不到，才算字体缺失。
    """
    if b"<text" not in data and b"<tspan" not in data:
        return []
    chains: list[tuple[str, ...]] = []
    for m in SVG_FONT_FAMILY.finditer(data):
        raw = m.group(1) or m.group(2)  # 属性写法落在组 1，style 写法落在组 2
        fams = tuple(
            p.strip(" \"'") for p in raw.decode("utf-8", "replace").split(",") if p.strip(" \"'")
        )
        if fams:
            chains.append(fams)
    return chains


_RFONTS_TAG = re.compile(r"<w:rFonts\b([^>]*)/?>")  # 只在 rFonts 标签内取属性
_RFONTS_ATTR = re.compile(r'w:(?:ascii|hAnsi|eastAsia|cs)="([^"]+)"')
# 主题字体引用：w:asciiTheme / w:hAnsiTheme = "majorHAnsi" / "minorHAnsi"（→ 主题的西文字体）；
# w:eastAsiaTheme = "majorEastAsia" / "minorEastAsia"（→ 主题的东亚字体，但主题里常是空的，见下）
_THEME_REF = re.compile(r'w:(ascii|hAnsi|eastAsia)Theme="(major|minor)(?:HAnsi|EastAsia)"')
_THEME_LATIN = re.compile(r'<a:latin typeface="([^"]+)"')
_THEME_EA = re.compile(r'<a:ea typeface="([^"]+)"')


def project_fonts(project, *, theme: bool = False) -> set[str]:
    """项目模板里声明的字体集合（小写）——"这个项目用什么字体"的权威来源。

    不是 profile：profile 的 [styles] 只是"角色 → 样式显示名"（body: Body Text），里面没有字体。
    真正的字体在基准模板 .docx 的 styles.xml（每个样式的 w:rFonts）。读它，所以核心不用硬编码
    任何具体字体（H6），换模板就换字体集合。

    ``theme=True`` 时再把**经主题引用**的西文字体也解析出来（``w:asciiTheme="minorHAnsi"`` →
    主题 minorFont 的 ``a:latin``）。默认不开：SVG 字体检查要保持 Q20 的保守做法——样式只经主题引用
    字体而主题里读不到名字时，宁可不判、不猜。主题的东亚字体（``a:ea``）通常是空的（按文字脚本各自
    取），读得到名字才收，读不到不猜。
    """
    import zipfile  # 放在 try 外：except 子句里要用 zipfile.BadZipFile，导入失败时不能在这里求值

    try:
        with zipfile.ZipFile(project.manifest.template_path) as z:
            xml = z.read("word/styles.xml").decode("utf-8")
            # 不能对整份 XML 扫属性：w:lang 里也有 w:eastAsia="zh-CN"（那是语言代码，不是字体）
            fonts = {
                a.group(1).lower()
                for tag in _RFONTS_TAG.finditer(xml)
                for a in _RFONTS_ATTR.finditer(tag.group(1))
            }
            if theme:
                fonts |= _theme_fonts(z, xml)
            return fonts
    except (OSError, KeyError, AttributeError, zipfile.BadZipFile):
        # BadZipFile 不是 OSError 的子类：模板 .docx 是 LFS 指针 / 被截断时 zipfile 抛它。
        # 以前没接住，lint 直接崩（退出 5）。读不到字体就不判 SVG 字体（没有依据）。
        return set()


def _theme_fonts(z, styles_xml: str) -> set[str]:
    """styles.xml 里经主题引用、能在主题部件里读到名字的字体（小写）。读不到就不收。"""
    slots: dict[str, set[str]] = {"latin": set(), "ea": set()}
    for m in _THEME_REF.finditer(styles_xml):
        slots["ea" if m.group(1) == "eastAsia" else "latin"].add(m.group(2))
    out: set[str] = set()
    for name in z.namelist():
        if not (name.startswith("word/theme/") and name.endswith(".xml")):
            continue
        theme_xml = z.read(name).decode("utf-8")
        for kind, rx in (("latin", _THEME_LATIN), ("ea", _THEME_EA)):
            for slot in slots[kind]:
                m = re.search(rf"<a:{slot}Font[^>]*>(.*?)</a:{slot}Font>", theme_xml, re.S)
                face = rx.search(m.group(1)) if m else None
                if face and face.group(1).strip():
                    out.add(face.group(1).strip().lower())
        break  # 文档只有一个主题部件；没有就什么都不收
    return out


_GLOB_CACHE: dict[tuple[str, str], list] = {}


def _attr_glob_to_regex(pattern: str) -> re.Pattern[str]:
    """把 .gitattributes 的模式编译成正则，语义按 gitignore（gitattributes 沿用同一套）：

    - 含 ``/``（开头或中间）→ 锚定到 .gitattributes 所在目录；不含 → 匹配任意层级的文件名
    - ``*`` 不跨 ``/``；``?`` 匹配单个非 ``/`` 字符
    - ``**/`` 匹配零或多层目录；``/**`` 结尾匹配里面的一切；``a/**/b`` 中间跨零或多层
    - 前导 ``/`` 无意义（已有中间斜杠时）

    以前只认 ``*.ext``、精确文件名、相对路径三种写法：``assets/gen/*.png``、``assets/**/*.png``、
    ``big.*`` 全判成"未跟踪"，于是样例 .gitattributes 注释里推荐的带目录写法不生效，
    缺图时 MISSING 会错误地说"拉取没有用"。
    """
    anchored = "/" in pattern
    pat = pattern.lstrip("/")
    out: list[str] = []
    i = 0
    n = len(pat)
    while i < n:
        c = pat[i]
        if c == "*":
            if pat.startswith("**/", i):
                out.append("(?:[^/]+/)*")
                i += 3
            elif pat.startswith("/**", i) and i + 3 == n:
                out.append("/.*")
                i += 3
            elif pat.startswith("**", i):
                out.append(".*")  # 其它位置的 ** 当普通 * 处理（文档说"视为常规星号"）
                i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    body = "".join(out)
    return re.compile(("^" if anchored else "(?:^|.*/)") + body + r"\Z", re.I)


def _lfs_patterns(ga: Path) -> list[tuple[re.Pattern[str], bool]]:
    """一份 .gitattributes 里所有管 filter 的规则：(模式正则, 是否开启 LFS)，按书写顺序。

    `-filter` 取消：git 的语义是后面的规则覆盖前面的，所以两边都要收、由调用方取最后一个匹配的。
    以前只收含 filter=lfs 的行——用户先全局开 LFS、再对某个文件 `-filter`，工具仍建议拉取。
    按（路径 + 文件内容）缓存。

    缓存键里**必须**有内容，不能只靠（大小 + 修改时间）：同一份 ``.gitattributes`` 被原地改写成
    大小相同、内容不同的版本时，在 Windows 上两次写入可能落在同一个时间戳刻度里，三个键全相同，
    缓存会把上一版的解析结果当成本次的——实测 6000 次里 1436 次给出相反的结论。
    读文本很便宜，贵的是逐行编译正则。
    """
    try:
        text = ga.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    key = (str(ga), text)
    cached = _GLOB_CACHE.get(key)
    if cached is None:
        cached = []
        for line in text.splitlines():
            rule = line.split("#", 1)[0].strip()
            if not rule:
                continue
            attrs = rule.split()[1:]
            # 只看 filter 这一个属性：filter=lfs（开）/ -filter（关）；diff=lfs / merge=lfs 不算数
            on = any(a == "filter=lfs" for a in attrs)
            off = any(a == "-filter" for a in attrs)
            if on or off:
                cached.append((_attr_glob_to_regex(rule.split()[0]), on))
        _GLOB_CACHE[key] = cached
    return cached


def lfs_tracked(root: Path, path: Path) -> bool:
    """这个路径在项目里是否由 Git LFS 管：看各级 .gitattributes 里盖到它的 filter 规则。

    git 的语义：更深层目录的 .gitattributes 优先于上层的，同一份文件里后面的覆盖前面的——
    所以按"根 → 文件所在目录"的顺序拼接所有规则，**最后一个匹配的**说了算。
    以前只读项目根那一份、也不认 `-filter`，用户按 git 的语义配好了，工具却给出相反的建议。

    只认项目自己声明的，不猜：没有规则盖到这个文件，就不建议 git lfs pull
    （文件不在多半是漏加了，叫人去拉取是误导）。模式语义见 ``_attr_glob_to_regex``。
    """
    decided: bool | None = None
    for ga in _gitattributes_chain(root, path):
        for rx, on in _lfs_patterns(ga):
            sub = _rel(path, ga.parent).replace("\\", "/")  # 该份文件的模式相对它所在目录
            if rx.match(sub):
                decided = on
    return decided is True


def _gitattributes_chain(root: Path, path: Path) -> list[Path]:
    """从项目根到文件所在目录，各级的 .gitattributes（存在的那种），由浅到深。"""
    out = []
    try:
        parts = path.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return out
    d = root
    for seg in parts[:-1]:  # 逐级目录，不含文件名本身
        ga = d / ".gitattributes"
        if ga.is_file():
            out.append(ga)
        d = d / seg
    # 循环结束后 d 停在文件所在目录——这一层也要查（用户最常把 .gitattributes 放在这里）。
    # 以前漏了它：先查再下钻，最后一级从没被检查过（off-by-one）。
    ga = d / ".gitattributes"
    if ga.is_file() and ga not in out:
        out.append(ga)
    return out


@dataclass
class AssetFact:
    """一个图片路径在磁盘上的事实。"""

    path: str  # 相对项目根，正斜杠
    abs_path: Path
    exists: bool = False
    is_pointer: bool = False
    pointer_oid: str | None = None
    pointer_size: int | None = None
    lfs_tracked: bool = False  # 项目的 .gitattributes 有 filter=lfs 规则盖到它（缺失时才建议拉取）
    media_type: str | None = None  # 按内容判定
    declared_type: str | None = None  # 清单声明（media_type），没有则按扩展名推断
    sha256: str | None = None
    pixels: tuple[int, int] | None = None
    entry: AssetEntry | None = None  # 清单里登记的那条（按路径对上）


@dataclass
class AssetReport:
    facts: dict[str, AssetFact] = field(default_factory=dict)  # path -> fact
    width_at: dict[tuple[str, int], str] = field(
        default_factory=dict
    )  # (file, line) -> Markdown 的 width
    used_by: dict[str, list[tuple[str, int]]] = field(
        default_factory=dict
    )  # path -> [(file, line)]
    by_id: dict[str, AssetFact] = field(default_factory=dict)  # asset ID -> fact
    partial: bool = False  # 只看了部分部件（--part）："谁没人用"没法回答


def _rel(p: Path, root: Path) -> str:
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def src_to_path(
    src: str, part_dir: Path, root: Path, path_base: str = "file", assets_root: Path | None = None
) -> Path:
    """把 Figure 的相对路径解析成绝对路径——**对账层与渲染层共用这一份**。

    path_base（清单 assets.path_base）：
    - "file"（默认）：相对 .md 所在目录；
    - "root"：相对项目根；
    - "assets"：相对清单 assets.root 登记的资源目录（图集中放一个目录、Markdown 里写相对它的路径——
      真实项目最自然的约定；以前 assets.root 这个键在路径解析里没人读，真实项目试点暴露）。
    以前两层各写一份，渲染层不知道有 path_base：path_base="root" 时对账层说"就绪"、渲染层
    却按 .md 目录找不到、静默跳过——lint / build 退出 0 而 DOCX 里一张图都没有（ADR 008 O1）。
    """
    base = {"file": part_dir, "root": root}.get(path_base) or (
        (root / assets_root) if assets_root else root
    )
    return (base / src).resolve()


def _figures(doc):
    for b in doc.blocks:
        if isinstance(b, Figure):
            yield b
        elif isinstance(b, FigureGroup):
            yield from b.items


def check_assets(
    project, docs: list[tuple[object, object]], c: Collector, *, judge_unused: bool = True
) -> AssetReport:
    """整清单对账：清单 ↔ 磁盘 ↔ Markdown。不构建、不联网。

    与渲染层同一条路径解析规则：Figure 的 src_path 相对 .md 所在目录（清单 path_base=file）
    或相对项目根。资产事实类规则（REMOTE-URL / OUTSIDE-ROOT / MISSING / LFS-POINTER /
    UNSUPPORTED-FORMAT …）统一由这里报；渲染层的 resolve_asset 只静默跳过拿不到本体的图。
    """

    root: Path = project.root
    if not root.is_dir():
        # 项目根不存在（纯语法的测试替身）：没有磁盘可对账，整个跳过，不报一堆假 MISSING
        return AssetReport()
    am = getattr(project, "assets", None)  # 清单文件不存在时就是 None：只做磁盘 ↔ Markdown 对账
    manifest_name = am.path.name if am is not None else "assets.toml"
    line_of = am.line_of if am is not None else {}  # asset ID → 清单里该条目的行号
    # 栅格图最低有效 dpi：profile 的 [assets.raster].min_dpi（默认 150）。以前是写死的常量，
    # profile 里写什么都不生效；而 [assets.svg].raster_min_dpi 是 SVG 转 PNG 后备的参数，不是它。
    raster_cfg = (project.profile.data.get("assets") or {}).get("raster") or {}
    min_dpi = int(raster_cfg.get("min_dpi") or DEFAULT_MIN_DPI)
    min_dpi_origin = (
        f"profile {getattr(project.profile, 'name', '')} 的 [assets.raster]"
        if raster_cfg.get("min_dpi")
        else "默认；可在 profile 的 [assets.raster] 调整"
    )
    fonts = project_fonts(project)
    report = AssetReport()
    path_base = getattr(project.manifest, "assets_path_base", "file")
    assets_root = getattr(project.manifest, "assets_root", "assets")

    def fact_for(abs_path: Path, rel: str) -> AssetFact:
        if rel in report.facts:
            return report.facts[rel]
        f = AssetFact(path=rel, abs_path=abs_path, exists=abs_path.is_file())
        report.facts[rel] = f
        if am is not None:
            f.entry = am.by_path.get(rel)
        if f.exists:
            data = abs_path.read_bytes()
            if len(data) < 400 and LFS_POINTER.search(data):
                f.is_pointer = True
                f.pointer_oid, f.pointer_size = parse_lfs_pointer(data)
            else:
                f.sha256 = hashlib.sha256(data).hexdigest()
                f.media_type = sniff(data, abs_path.suffix)
                if f.media_type == "image/png":
                    f.pixels = png_size(data)
                elif f.media_type == "image/jpeg":
                    f.pixels = jpeg_size(data)
        if f.entry is not None:
            f.declared_type = f.entry.media_type or MEDIA_BY_EXT.get(abs_path.suffix.lower())
            report.by_id[f.entry.id] = f
        return f

    # ---- 1. Markdown 引用的每张图 ----
    for part, doc in docs:
        if part is None or getattr(part, "source", None) is None:
            continue
        part_dir = (root / part.source).resolve().parent
        for fig in _figures(doc):
            src = fig.src_path
            loc = Location(file=fig.src.file, line=fig.src.line_start)
            if "://" in src or src.startswith("data:"):
                # 资产事实类诊断统一由这里报（渲染层只报转换类的）；默认不下载远程图片
                c.add(
                    Diagnostic(
                        "ASSET/REMOTE-URL",
                        get("ASSET/REMOTE-URL").default,
                        f"不下载远程图片：{src}",
                        expected="项目内的本地图片（构建只用本地资源）",
                        location=loc,
                    )
                )
                continue
            p = src_to_path(src, part_dir, root, path_base, assets_root)
            try:
                p.relative_to(root.resolve())
            except ValueError:
                c.add(
                    Diagnostic(
                        "ASSET/OUTSIDE-ROOT",
                        get("ASSET/OUTSIDE-ROOT").default,
                        f"图片越出项目根：{src}",
                        expected="图片位于项目目录内",
                        location=loc,
                    )
                )
                continue
            rel = _rel(p, root)
            fact_for(p, rel)
            report.used_by.setdefault(rel, []).append((fig.src.file, fig.src.line_start))
            if getattr(fig, "width", None):
                report.width_at[(fig.src.file, fig.src.line_start)] = str(fig.width)

    # ---- 1b. 每个文件报一次（不是每个引用处报一次）----
    # 同一个 LFS 指针被 3 处引用时以前报 3 条一模一样的 LFS-POINTER，每条建议同一条 pull 命令：
    # 用户拉一次就全解决，却要读三遍。位置取首处，消息里注明另在几处。
    # 完整的引用处清单仍可查：assets list / assets deps 按引用处逐行列。
    for rel in sorted(report.used_by):
        first_file, first_line = min(report.used_by[rel], key=lambda t: (t[0], t[1]))
        _check_fact(
            report.facts[rel],
            c,
            Location(file=first_file, line=first_line),
            root=root,
            manifest_name=manifest_name,
            line_of=line_of,
            fonts=fonts,
            other_refs=len(report.used_by[rel]) - 1,
            min_dpi=min_dpi,
            min_dpi_origin=min_dpi_origin,
        )
        _check_resolution(report, rel, c, min_dpi, min_dpi_origin)

    # ---- 1c. fallback：SVG 的 PNG 后备（项目预先审过的那张）也算"被用到"，文件也得在 ----
    if am is not None:
        by_id = {e.id: e for e in am.entries}
        for e in am.entries:
            if not e.fallback or e.fallback not in by_id:
                continue  # 指向不存在的 ID 由清单语义层报 ASSET/UNKNOWN-ID
            fb = by_id[e.fallback]
            fb_rel = fb.path.replace("\\", "/")
            owner = next(
                (
                    (fn, ln)
                    for rel in report.used_by
                    if report.facts.get(rel) and report.facts[rel].entry is e
                    for fn, ln in report.used_by[rel]
                ),
                None,
            )
            if owner is not None:
                report.used_by.setdefault(fb_rel, []).append(owner)
            if not fb_rel:
                continue
            fb_path = root / fb_rel
            if not fb_path.is_file():
                f = AssetFact(path=fb_rel, abs_path=fb_path, exists=False, entry=fb)
                report.facts.setdefault(fb_rel, f)
                hint = (
                    _pull_hint(f)
                    if lfs_tracked(root, fb_path)
                    else "补上这张后备图，或从清单去掉 fallback"
                )
                c.add(
                    Diagnostic(
                        "ASSET/MISSING",
                        get("ASSET/MISSING").default,
                        f"图片文件不存在：{fb_rel}（asset {fb.id}，是 {e.id} 的 fallback）",
                        expected=f"存在 {fb_rel}",
                        suggestion=hint,
                        location=Location(file=manifest_name, line=line_of.get(fb.id)),
                    )
                )

    # ---- 2. 清单自身：没用到的、没声明许可的 ----
    if am is not None:
        for e in am.entries:
            rel = e.path.replace("\\", "/")
            # 只看了部分部件（--part）时不判"没人用"：别的部件没看，这个结论下不了
            if judge_unused and rel not in report.used_by:
                _unused(c, e, manifest_name, line_of.get(e.id))
            if e.license is None:
                c.add(
                    Diagnostic(
                        "ASSET/NO-LICENSE",
                        get("ASSET/NO-LICENSE").default,
                        f"资产 {e.id} 未声明许可",
                        expected="license = 'SPDX 标识 | proprietary | unknown'",
                        location=Location(file=manifest_name, line=line_of.get(e.id)),
                    )
                )
    return report


def parse_lfs_pointer(data: bytes) -> tuple[str | None, int | None]:
    """从 LFS 指针内容里取 oid（十六进制串）与本体字节数。取不到的那项为 None。"""
    m = LFS_OID.search(data)
    oid = m.group(1).decode() if m else None
    m = LFS_SIZE.search(data)
    return oid, int(m.group(1)) if m else None


def lfs_pointer_tail(oid: str | None, size: int | None) -> str:
    """ "，本体 482.1 kB（oid sha256:9b2f5c8e1d3a…）"——LFS 指针诊断里定位本体用的那段。
    图片（ASSET/LFS-POINTER）与基准模板（CFG/TEMPLATE-LFS-POINTER）共用，只写一遍。"""
    size_part = f"，本体 {_human_size(size)}" if size else ""
    oid_part = f"（oid sha256:{oid[:12]}…）" if oid else ""
    return size_part + oid_part


def _human_size(n: int) -> str:
    """字节数按大小选单位：B / kB / MB / GB。9993 B 以前显示"0.0 MB"，完全没用的信息。"""
    for unit, scale in (("GB", 1e9), ("MB", 1e6), ("kB", 1e3)):
        if n >= scale:
            return f"{n / scale:.1f} {unit}"
    return f"{n} B"


def _also(n: int) -> str:
    """同一文件另在几处被引用（首处已在 location 里）。"""
    return f"，另在 {n} 处引用" if n else ""


def _aid(e: AssetEntry | None) -> str:
    return f"（asset {e.id}）" if e is not None else ""


def _pull_hint(f: AssetFact) -> str:
    """最小补拉建议：只拉这一个路径，不拉全库（brief.md:85）。"""
    oid = f"  （oid sha256:{f.pointer_oid[:12]}…）" if f.pointer_oid else ""
    return f'git lfs pull --include="{f.path}"{oid}'


def _check_fact(
    f: AssetFact,
    c: Collector,
    loc: Location,
    *,
    root: Path,
    manifest_name: str,
    line_of: dict[str, int],
    fonts: set[str],
    other_refs: int = 0,
    min_dpi: int = DEFAULT_MIN_DPI,
    min_dpi_origin: str = "默认",
) -> None:
    """对一张被引用的图逐条核对。顺序：先"有没有本体"，再"本体对不对"。"""
    e = f.entry
    if not f.exists:
        # 文件不在：只有项目自己声明了该类文件走 LFS，才建议拉取；否则就是漏加文件，别误导
        f.lfs_tracked = lfs_tracked(root, f.abs_path)
        hint = (
            _pull_hint(f)
            if f.lfs_tracked
            else "补上文件（它不在项目的 .gitattributes LFS 规则里，拉取没有用）"
        )
        c.add(
            Diagnostic(
                "ASSET/MISSING",
                get("ASSET/MISSING").default,
                f"图片文件不存在：{f.path}{_aid(e)}{_also(other_refs)}",
                expected=f"存在 {f.path}",
                suggestion=hint,
                location=loc,
            )
        )
        return
    if f.is_pointer:
        # 任务书点名：asset ID、路径、预期类别、最小补拉建议
        expect = f.declared_type or MEDIA_BY_EXT.get(f.abs_path.suffix.lower()) or "未知"
        size = f"，本体 {_human_size(f.pointer_size)}" if f.pointer_size else ""
        c.add(
            Diagnostic(
                "ASSET/LFS-POINTER",
                get("ASSET/LFS-POINTER").default,
                f"文件是 Git LFS 指针而非本体：{f.path}{_aid(e)}，预期 {expect}{size}{_also(other_refs)}",
                expected="真实图片内容（二进制）",
                suggestion=_pull_hint(f),
                location=loc,
            )
        )
        return
    if e is None:
        # 没登记也能构建（渲染层按扩展名处理）；但清单是溯源的依据
        c.add(
            Diagnostic(
                "ASSET/UNREGISTERED",
                get("ASSET/UNREGISTERED").default,
                f"图片未在资源清单登记：{f.path}",
                expected="在 assets.toml 增加 [[assets]] 条目（稳定 ID、许可、来源）",
                location=loc,
            )
        )
    supported_ext = f.abs_path.suffix.lower() in IMG_EXT
    if f.media_type is None or not supported_ext:
        # 渲染层按扩展名决定能不能嵌：内容认得出但扩展名不在支持列表（x.gif 实为 PNG）也一样会被
        # 静默跳过——以前这里不报，build 退出 0 而图丢了（ADR 008 O2）。
        what = (
            f"无法识别图片内容：{f.path}"
            if f.media_type is None
            else f"不支持的图片扩展名 {f.abs_path.suffix}（实际内容 {f.media_type}）：{f.path}"
        )
        c.add(
            Diagnostic(
                "ASSET/UNSUPPORTED-FORMAT",
                get("ASSET/UNSUPPORTED-FORMAT").default,
                what,
                expected="扩展名为 .png / .jpg / .jpeg / .svg，且内容与扩展名一致",
                suggestion=None
                if f.media_type is None
                else "把扩展名改成 "
                + "/".join(ext for ext, t in MEDIA_BY_EXT.items() if t == f.media_type)
                + " 再引用",
                location=loc,
            )
        )
        return
    if f.declared_type and f.declared_type != f.media_type:
        c.add(
            Diagnostic(
                "ASSET/MEDIA-TYPE-MISMATCH",
                get("ASSET/MEDIA-TYPE-MISMATCH").default,
                f"声明的类型 {f.declared_type} 与实际内容 {f.media_type} 不符：{f.path}",
                expected=f"{f.declared_type} 文件",
                suggestion="改扩展名，或修正清单的 media_type",
                location=loc,
            )
        )
    if f.media_type == "image/svg+xml":
        # SVG 安全与外链：读字节即可判，不是"转换时才知道"——归对账层（单一来源）。
        # 以前只在 build 报，lint / assets check 对不安全的 SVG 退出 0：预检假绿（ADR 008 O3）。
        svg_bytes = f.abs_path.read_bytes()
        if UNSAFE_SVG.search(svg_bytes):
            c.add(
                Diagnostic(
                    "ASSET/SVG-UNSAFE",
                    get("ASSET/SVG-UNSAFE").default,
                    f"SVG 含脚本 / 事件属性 / 外部实体：{f.path}",
                    expected="不含 <script>、on* 事件、foreignObject、<!ENTITY",
                    suggestion="重新导出为纯矢量图形；SVG 由工具生成时关闭脚本与交互选项",
                    location=loc,
                )
            )
        if EXTERNAL_SVG.search(svg_bytes):
            c.add(
                Diagnostic(
                    "ASSET/SVG-EXTERNAL",
                    get("ASSET/SVG-EXTERNAL").default,
                    f"SVG 引用外部资源 / DOCTYPE：{f.path}",
                    expected="自包含的 SVG（字体转轮廓、图片内嵌、不含 DOCTYPE）",
                    suggestion="把外部资源嵌进 SVG，或去掉 DOCTYPE",
                    location=loc,
                )
            )
        # SVG 里的文字依赖查看端有字体：某条 font-family 回退链**整条**都不在项目模板的字体里时，
        # 转 PNG 后备或在别的机器上会回退成别的字体，中文可能变方块——必须可见（warn）。
        chains = svg_font_families(f.abs_path.read_bytes())
        dead = [
            chain
            for chain in chains
            if not any(fam.lower() in fonts for fam in chain)
            and not any(fam.lower() in GENERIC_FAMILIES for fam in chain)
        ]
        if dead and fonts:  # 模板没登记任何字体时不判（没有依据）
            c.add(
                Diagnostic(
                    "ASSET/SVG-FONT-MISSING",
                    get("ASSET/SVG-FONT-MISSING").default,
                    f"SVG 的文字依赖项目模板没有的字体：{'；'.join(', '.join(c) for c in dead)}（{f.path}）",
                    expected="font-family 回退链里至少一个是项目模板登记的字体："
                    + "、".join(sorted(fonts)[:6])
                    + ("…" if len(fonts) > 6 else ""),
                    suggestion="把图中文字转为轮廓（path）后重新导出，或在回退链里加上模板登记的字体",
                    location=loc,
                )
            )
    if e is not None and e.sha256 and e.sha256.lower() != (f.sha256 or ""):
        c.add(
            Diagnostic(
                "ASSET/HASH-MISMATCH",
                get("ASSET/HASH-MISMATCH").default,
                f"资产 {e.id} 内容与清单登记的 sha256 不符：{f.path}",
                expected=e.sha256[:12] + "…",
                context=(f.sha256 or "")[:12] + "…",
                suggestion="源图被替换过。若确属有意更换：更新清单 sha256 并记录来源与版本；否则恢复原文件",
                # 登记在清单里：位置指向该条目自己的 [[assets]] 表头
                location=Location(file=manifest_name, line=line_of.get(e.id)),
            )
        )
    # LOW-RESOLUTION 不在这里判：它取决于每个引用处的显示宽度，见 1b 循环


def _check_resolution(
    report: AssetReport, rel: str, c: Collector, min_dpi: int, min_dpi_origin: str
) -> None:
    """按每个引用处的显示宽度算栅格图的有效 dpi（LOW-RESOLUTION）。

    宽度以 Markdown 的 ``{width=120mm}`` 为准，没写才用清单登记的 ``width_mm``。以前只认清单，
    而多数人只在 Markdown 里写宽度——没登记 width_mm 的图完全不查；同一张图被不同宽度引用时
    有效 dpi 也不同（宽的那处更容易不够），所以按引用处判。
    """
    f = report.facts[rel]
    e = f.entry
    if not f.pixels:
        return
    for file, line in report.used_by[rel]:
        w_attr = report.width_at.get((file, line))
        w_src = " Markdown 的 width"
        if w_attr is None:
            w_attr = e.width_mm if e is not None else None
            w_src = " 清单的 width_mm"
        if not w_attr:
            continue
        try:
            w_mm = float(str(w_attr).rstrip("%").removesuffix("mm"))
        except ValueError:
            continue
        if w_mm <= 0:
            continue
        dpi = f.pixels[0] / (w_mm / 25.4)
        if dpi >= min_dpi:
            continue
        who = f"资产 {e.id}" if e is not None else f"图片 {f.path}"
        c.add(
            Diagnostic(
                "ASSET/LOW-RESOLUTION",
                get("ASSET/LOW-RESOLUTION").default,
                f"{who} 在 {w_mm:g} mm 宽下仅 {dpi:.0f} dpi（{f.pixels[0]}×{f.pixels[1]} px）"
                f"，低于阈值 {min_dpi} dpi（{min_dpi_origin}）",
                expected=f"≥ {min_dpi} dpi",
                suggestion="换更高分辨率源图，或减小显示宽度；"
                "质量要求不同可在 profile 的 [assets.raster] 调 min_dpi",
                context=f"显示宽度来自{w_src}",
                location=Location(file=file, line=line),
            )
        )


def _unused(c: Collector, e: AssetEntry, manifest_name: str, line: int | None) -> None:
    c.add(
        Diagnostic(
            "ASSET/UNUSED",
            get("ASSET/UNUSED").default,
            f"资产 {e.id} 在清单里登记但没有任何 Markdown 引用：{e.path}",
            expected="被某张图引用，或从清单移除",
            location=Location(file=manifest_name, line=line),
        )
    )
