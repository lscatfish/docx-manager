"""阶段 4：资源清单 ↔ 磁盘 ↔ Markdown 对账；缺对象的失败模拟（任务书 brief.md:122）。

"文件存在"不等于"文件是本体"：LFS 指针也存在。缺对象时必须报 asset ID、路径、预期类别和
最小补拉建议（brief.md:85），不给"文件存在"就算通过。
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from pathlib import Path

from docxmgr.assets import jpeg_size, lfs_tracked, png_size, sniff
from helpers import _run, init_project, load


def _png(w: int = 300, h: int = 200) -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00" * (w * 3 + 1) * h))
        + chunk(b"IEND", b"")
    )


def _minimal_jpeg(w: int = 64, h: int = 48) -> bytes:
    """带 SOF0 段的最小 JPEG：python-docx 能读出尺寸（只有文件头的假 JPEG 会在嵌入时失败）。"""
    sof0 = (
        b"\xff\xc0"
        + struct.pack(">H", 17)
        + bytes([8])
        + struct.pack(">HH", h, w)
        + bytes([3, 1, 0x11, 0, 2, 0x11, 1, 3, 0x11, 1])
    )
    sos = (
        b"\xff\xda"
        + struct.pack(">H", 12)
        + bytes([3, 1, 0, 2, 0x11, 3, 0x11, 0, 0x3F, 0])
        + b"\x12\x34"
    )
    return (
        b"\xff\xd8\xff\xe0"
        + struct.pack(">H", 16)
        + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        + sof0
        + sos
        + b"\xff\xd9"
    )


POINTER = (
    b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a1" * 32 + b"\nsize 2345678\n"
)


def _project(tmp_path: Path) -> Path:
    """一张好图 + 六种坏情况的合成项目。"""
    root = init_project(tmp_path, title="坏资产")
    (root / "assets").mkdir(exist_ok=True)
    good = _png(1200, 800)  # 100 mm 宽下约 305 dpi：够用，不该触发 LOW-RESOLUTION
    (root / "assets" / "good.png").write_bytes(good)
    (root / "assets" / "photo.png").write_bytes(POINTER)  # LFS 指针
    (root / "assets" / "fake.png").write_bytes(_minimal_jpeg())  # 叫 .png 实为 JPEG
    (root / "assets" / "tiny.png").write_bytes(_png(20, 10))  # 低分辨率
    (root / "assets" / "chart.png").write_bytes(_png(1200, 800))  # 登记的 sha256 故意不对
    (root / "assets" / "orphan.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8"
    )
    (root / "assets" / "stray.png").write_bytes(_png(1200, 800))  # 未登记
    (root / "assets" / "broken.png").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 200)  # 截断的 JPEG
    body = "\n\n".join(
        f"![{alt}](../assets/{name}){{#fig:{i} width={w}}}"
        for i, (alt, name, w) in enumerate(
            [
                ("好图", "good.png", "100mm"),
                ("照片", "photo.png", "100mm"),
                ("假PNG", "fake.png", "100mm"),
                ("太小", "tiny.png", "120mm"),
                ("被换过", "chart.png", "100mm"),
                ("没登记", "stray.png", "100mm"),
                ("损坏", "broken.png", "100mm"),
                ("不存在", "nope.png", "100mm"),
            ]
        )
    )
    (root / "body" / "01_overview.md").write_text(
        f"# 概述 {{#sec:a}}\n\n## 背景 {{#sec:b}}\n\n{body}\n", encoding="utf-8"
    )
    import hashlib

    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        + "\n".join(
            f'[[assets]]\nid = "{aid}"\npath = "assets/{name}"\nlicense = "proprietary"\n{extra}\n'
            for aid, name, extra in [
                ("fig-good", "good.png", f'sha256 = "{hashlib.sha256(good).hexdigest()}"'),
                ("fig-photo", "photo.png", ""),
                ("fig-fake", "fake.png", ""),
                ("fig-tiny", "tiny.png", 'width_mm = "120"'),
                ("fig-chart", "chart.png", f'sha256 = "{hashlib.sha256(good + b"x").hexdigest()}"'),
                ("fig-orphan", "orphan.svg", ""),
            ]
        ),
        encoding="utf-8",
        newline="\n",
    )
    return root


def _assets(tmp_path: Path) -> dict[str, list]:
    c, proj = load(_project(tmp_path))
    assert proj is not None
    from docxmgr.md.parser import parse_markdown

    docs = [
        (p, parse_markdown((proj.root / p.source).read_text(encoding="utf-8"), file=p.source))
        for p in proj.manifest.parts
        if p.source
    ]
    from docxmgr.assets import check_assets

    check_assets(proj, docs, c)
    out: dict[str, list] = {}
    for d in c.items:
        out.setdefault(d.rule_id, []).append(d)
    return out


# ---------------- 内容判定 ----------------


def test_sniff_uses_magic_not_extension():
    assert sniff(_png(), ".jpg") == "image/png"  # 扩展名说 JPEG，内容是 PNG → 以内容为准
    assert sniff(_minimal_jpeg(), ".png") == "image/jpeg"
    assert (
        sniff(b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>', ".txt")
        == "image/svg+xml"
    )
    assert sniff(POINTER, ".png") is None  # 指针不是图片
    assert sniff(b"GIF89a" + b"\x00" * 30, ".png") is None  # 不支持的类型不猜


def test_image_sizes():
    assert png_size(_png(123, 45)) == (123, 45)
    assert jpeg_size(_minimal_jpeg(64, 48)) == (64, 48)
    assert png_size(POINTER) is None
    assert jpeg_size(b"\xff\xd8\xff\xe0" + b"\x00" * 10) is None  # 截断


def test_lfs_tracked_only_trusts_project_gitattributes(tmp_path: Path):
    p = tmp_path / "assets" / "x.PNG"
    assert lfs_tracked(tmp_path, p) is False  # 没有 .gitattributes
    (tmp_path / ".gitattributes").write_text("*.svg diff=text\n", encoding="utf-8")
    assert lfs_tracked(tmp_path, p) is False  # 有文件但没盖到 png
    (tmp_path / ".gitattributes").write_text(
        "*.png filter=lfs diff=lfs merge=lfs -text\n# *.jpg filter=lfs\n", encoding="utf-8"
    )
    assert lfs_tracked(tmp_path, p) is True  # 后缀大小写不敏感；注释里的规则不算
    (tmp_path / ".gitattributes").write_text("assets/special.png filter=lfs\n", encoding="utf-8")
    assert lfs_tracked(tmp_path, tmp_path / "assets" / "special.png") is True
    assert lfs_tracked(tmp_path, p) is False


# ---------------- 缺对象的失败模拟 ----------------


def test_lfs_pointer_reports_id_path_category_and_minimal_pull(tmp_path: Path):
    """任务书点名：asset ID、路径、预期类别、最小补拉建议。"""
    (d,) = _assets(tmp_path)["ASSET/LFS-POINTER"]
    msg = d.message
    assert "asset fig-photo" in msg and "assets/photo.png" in msg, msg
    assert "预期 image/png" in msg and "2.3 MB" in msg, msg
    assert (
        d.suggestion == 'git lfs pull --include="assets/photo.png"  （oid sha256:a1a1a1a1a1a1…）'
    ), d.suggestion
    assert d.location.line == 7 and d.location.file.endswith("01_overview.md"), d.format_text()


def test_missing_hint_depends_on_whether_project_declares_lfs(tmp_path: Path):
    """文件不在：只有项目自己声明了该类走 LFS 才建议拉取——否则就是漏加，叫人拉取是误导。"""
    (d,) = _assets(tmp_path)["ASSET/MISSING"]
    assert "拉取没有用" in d.suggestion, d.suggestion
    (tmp_path / ".gitattributes").write_text(
        "*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    (d,) = _assets(tmp_path)["ASSET/MISSING"]
    assert d.suggestion == 'git lfs pull --include="assets/nope.png"', d.suggestion


def test_each_failure_mode_is_caught(tmp_path: Path):
    got = _assets(tmp_path)
    assert "ASSET/HASH-MISMATCH" in got  # 源图被换过
    assert "ASSET/MEDIA-TYPE-MISMATCH" in got  # 扩展名与内容不符
    # 唯一的低分辨率反例是 tiny.png（20×10 px）；fake.png 是最小 JPEG，也低——它是"类型不符"的反例，
    # LOW-RESOLUTION 现在按 Markdown 的宽度逐处判，所以它也会出现。只断言 tiny 那条在。
    lows = [d for d in got.get("ASSET/LOW-RESOLUTION", []) if "fig-tiny" in d.message]
    (low,) = lows
    assert "4 dpi" in low.message and "20×10 px" in low.message, low.message
    assert not any(
        "fig-good" in d.message or "fig-chart" in d.message
        for d in got.get("ASSET/LOW-RESOLUTION", [])
    ), "够分辨率的图不该报"
    assert "ASSET/UNREGISTERED" in got  # 没登记
    assert "ASSET/UNUSED" in got  # 登记了没人用
    assert not any(r.startswith("CFG/") for r in got), got.keys()  # 清单本身没写错


def test_hash_mismatch_points_at_the_manifest_and_tells_how_to_decide(tmp_path: Path):
    (d,) = _assets(tmp_path)["ASSET/HASH-MISMATCH"]
    assert "fig-chart" in d.message and "assets/chart.png" in d.message
    # 位置指向清单里 fig-chart 那一条自己的 [[assets]] 表头——行号从清单原文查，不写死
    lines = (tmp_path / "assets.toml").read_text(encoding="utf-8").splitlines()
    id_line = next(i for i, ln in enumerate(lines, 1) if ln == 'id = "fig-chart"')
    header = max(i for i, ln in enumerate(lines[:id_line], 1) if ln == "[[assets]]")
    assert d.location.file == "assets.toml" and d.location.line == header, d.format_text()
    assert "有意更换" in d.suggestion and "恢复原文件" in d.suggestion, d.suggestion


# ---------------- 损坏图片：build 不得以"内部错误"崩溃 ----------------


def test_broken_image_fails_the_build_cleanly(tmp_path: Path, capsys):
    """截断的 JPEG：对账层只看文件头看不出截断，嵌入时才知道。以前异常穿到顶层，退出 5。
    现在是 error（不崩），按 H9 默认不写产物；--keep-going 时其它图与正文照常生成。"""
    root = _project(tmp_path)
    code = _run(["-C", str(root), "build"])
    out = capsys.readouterr().out
    assert code == 1, f"应是'有 error'退出 1，实际 {code}\n{out}"
    assert "ASSET/CONVERT-FAILED" in out and "broken.png" in out, out
    assert "内部错误" not in out
    assert not any((root / "build").glob("*.docx")), "有 error：默认不写出产物（H9）"
    assert _run(["-C", str(root), "build", "--keep-going"]) == 1
    assert any((root / "build").glob("*.docx")), "--keep-going：其它图与正文照常生成"


def test_asset_diagnostics_appear_once_under_verify_build(tmp_path: Path, capsys):
    """对账有两个入口（lint 与 build_project），verify --build 两个都跑：同一张图只能报一次。"""
    root = _project(tmp_path)
    (tmp_path / ".gitattributes").write_text(
        "*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    _run(["-C", str(root), "verify", "--build", "--levels", "source,docx"])
    out = capsys.readouterr().out
    for needle in (
        "ASSET/LFS-POINTER",
        "ASSET/MISSING",
        "ASSET/HASH-MISMATCH",
        "ASSET/CONVERT-FAILED",
    ):
        assert out.count(needle) == 1, f"{needle} 出现 {out.count(needle)} 次\n{out}"
    # 单独 lint、单独 build 各自照常报告
    _run(["-C", str(root), "lint"])
    assert "ASSET/LFS-POINTER" in capsys.readouterr().out
    _run(["-C", str(root), "build"])
    assert "ASSET/LFS-POINTER" in capsys.readouterr().out


# ---------------- 清单语义层 ----------------


def test_manifest_semantics(tmp_path: Path):
    root = init_project(tmp_path, title="语义")
    (root / "assets.toml").write_text(
        'schema_version = 1\n\n[[assets]]\nid = "a"\npath = "assets/a.png"\nsha256 = "abc123"\n'
        'fallback = "nope"\n\n[[assets]]\nid = "b"\npath = "assets/b.png"\nderived_from = "ghost"\n'
        'embed = "weird"\n\n[[assets]]\nid = "a"\npath = "assets/c.png"\n',
        encoding="utf-8",
        newline="\n",
    )
    c, proj = load(tmp_path)
    assert proj is not None
    by = {}
    for d in c.items:
        by.setdefault(d.rule_id, []).append(d)
    (ref1, ref2) = sorted(by["ASSET/UNKNOWN-ID"], key=lambda d: d.location.line)
    assert "fallback = 'nope'" in ref1.message and ref1.location.line == 3, ref1.format_text()
    assert "derived_from = 'ghost'" in ref2.message and ref2.location.line == 9, ref2.format_text()
    (bad_hash,) = [d for d in by["CFG/SCHEMA"] if "sha256" in d.message]
    assert "64 位十六进制" in bad_hash.message and bad_hash.location.line == 3, (
        bad_hash.format_text()
    )
    (dup,) = by["CFG/DUP-ASSET-ID"]
    assert dup.location.line == 15, dup.format_text()  # 指向第二次出现的那个条目
    assert all(d.location.file == "assets.toml" for ds in by.values() for d in ds), "位置用相对路径"


def test_good_assets_are_silent(tmp_path: Path):
    """两张合规的图：一条 ASSET 诊断都不该有。"""
    root = init_project(tmp_path, title="好资产")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.png").write_bytes(_png(1200, 800))  # 100 mm 宽下约 305 dpi
    import hashlib

    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n![甲](../assets/a.png){#fig:a width=100mm}\n", encoding="utf-8"
    )
    (root / "assets.toml").write_text(
        f'schema_version = 1\n\n[[assets]]\nid = "fig-a"\npath = "assets/a.png"\n'
        f'sha256 = "{hashlib.sha256(_png(1200, 800)).hexdigest()}"\nlicense = "CC-BY-4.0"\nsource = "self-drawn"\n',
        encoding="utf-8",
        newline="\n",
    )
    c, proj = load(tmp_path)
    assert proj is not None
    from docxmgr.assets import check_assets
    from docxmgr.md.parser import parse_markdown

    docs = [
        (p, parse_markdown((proj.root / p.source).read_text(encoding="utf-8"), file=p.source))
        for p in proj.manifest.parts
        if p.source
    ]
    check_assets(proj, docs, c)
    assert [d.format_text() for d in c.items if d.rule_id.startswith("ASSET/")] == []


# ---------------- docxmgr assets list / check / deps ----------------


def _bad_project(tmp_path: Path) -> Path:
    """复用 test_assets 的合成项目：一张 LFS 指针 + 一张缺失 + 一张登记了没人用。"""
    import test_assets

    return test_assets._project(tmp_path)


def test_assets_list_shows_state_per_part(tmp_path: Path, capsys):
    from helpers import _run

    root = _bad_project(tmp_path)
    assert _run(["-C", str(root), "assets", "list"]) == 0
    out = capsys.readouterr().out
    assert "body/01_overview.md" in out
    assert "asset fig-photo  [LFS 指针（本体未拉取）]" in out, out
    assert "assets/nope.png  （未登记）  [不存在]" in out, out
    assert "asset fig-orphan  assets/orphan.svg" in out, out  # 登记了没人用
    assert "（未登记）  [未登记]" not in out, "同一行不说两遍"


def test_assets_deps_gives_minimal_pull_command(tmp_path: Path, capsys):
    """任务书：指定范围的素材拉取——只拉缺的，不拉全库。"""
    from helpers import _run

    root = _bad_project(tmp_path)
    assert _run(["--format", "json", "-C", str(root), "assets", "deps"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["need_pull"] == ["assets/photo.png"], data["need_pull"]
    assert data["pull_command"] == 'git lfs pull --include="assets/photo.png"', data["pull_command"]
    assert data["registered_unused"] == ["assets/orphan.svg"]
    by = {a["path"]: a for a in data["assets"]}
    assert (
        by["assets/photo.png"]["state"] == "pointer"
        and by["assets/photo.png"]["asset_id"] == "fig-photo"
    )
    assert by["assets/nope.png"]["state"] == "missing"
    assert by["assets/good.png"]["state"] == "ok"


def test_assets_markdown_only_does_not_touch_disk_state(tmp_path: Path, capsys):
    """仅看 Markdown：不报告 LFS 指针 / 不存在——新人没拉 LFS 时也能先知道要哪些东西。"""
    from helpers import _run

    root = _bad_project(tmp_path)
    assert _run(["--format", "json", "-C", str(root), "assets", "deps", "--markdown-only"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["markdown_only"] is True
    assert data["need_pull"] == [] and data["pull_command"] is None
    assert all(a["state"] == "unknown" for a in data["assets"]), data["assets"]
    assert {a["path"] for a in data["assets"]} >= {"assets/photo.png", "assets/nope.png"}


def test_assets_check_exit_code_follows_diagnostics(tmp_path: Path, capsys):
    from helpers import _run

    root = _bad_project(tmp_path)
    assert _run(["-C", str(root), "assets", "check"]) == 1
    assert "ASSET/LFS-POINTER" in capsys.readouterr().out
    # 删掉 Markdown 里的坏引用后应退出 0：只剩没人用的 fig-orphan（info）
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![好图](../assets/good.png){#fig:0 width=100mm}\n",
        encoding="utf-8",
    )
    assert _run(["-C", str(root), "assets", "check"]) == 0


def test_assets_part_filter_and_bad_part(tmp_path: Path, capsys):
    from helpers import _run

    root = _bad_project(tmp_path)
    part_id = next(
        p.id for p in load(root)[1].manifest.parts if p.source and p.source.startswith("body/")
    )
    assert _run(["-C", str(root), "assets", "list", "--part", part_id]) == 0
    assert "body/01_overview.md" in capsys.readouterr().out
    assert _run(["-C", str(root), "assets", "list", "--part", "no-such-part"]) == 3
    assert "没有匹配到任何部件" in capsys.readouterr().err


def test_assets_without_subcommand_is_usage_error(tmp_path: Path, capsys):
    from helpers import _run

    assert _run(["-C", str(_bad_project(tmp_path)), "assets"]) == 3
    assert "用法" in capsys.readouterr().err


def test_assets_is_no_longer_a_stub():
    """占位命令表里不该再有 assets。"""
    import docxmgr.commands.stubs as stubs

    assert not hasattr(stubs, "register_assets")


# ---------------- SVG 文字依赖的字体 ----------------


def _svg_project(tmp_path: Path) -> Path:
    """四种 SVG：一条整条不可用的回退链 / 链里有通用族 / 命中模板的中文名 / 无文字与已转轮廓。"""
    root = init_project(tmp_path, title="字体")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "bad.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text font-family="Comic Sans MS, 某个没有的字体">甲</text>'
        "<text style=\"font-family:'SimHei', sans-serif\">乙</text></svg>",
        encoding="utf-8",
    )
    (root / "assets" / "good.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text font-family="SimSun, 宋体, serif">丙</text></svg>',
        encoding="utf-8",
    )
    (root / "assets" / "paths.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>', encoding="utf-8"
    )
    (root / "assets" / "outlined.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><g font-family="NobodyHasThis"><path d="M0 0"/></g></svg>',
        encoding="utf-8",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n"
        "![坏](../assets/bad.svg){#fig:a width=100mm}\n\n![好](../assets/good.svg){#fig:b width=100mm}\n\n"
        "![路径](../assets/paths.svg){#fig:c width=100mm}\n\n![轮廓](../assets/outlined.svg){#fig:d width=100mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    # 配一份清单，让输出里只有字体这一种诊断（init 自带的示例条目 fig-arch 指向不存在的图，一并覆盖）
    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        + "\n".join(
            f'[[assets]]\nid = "fig-{n}"\npath = "assets/{n}.svg"\nlicense = "proprietary"\n'
            for n in ("bad", "good", "paths", "outlined")
        ),
        encoding="utf-8",
        newline="\n",
    )
    return root


def test_svg_font_chain_is_parsed_whole():
    from docxmgr.assets import svg_font_families

    chains = svg_font_families(
        b'<text font-family="A, B">x</text><text style="font-family:\'C\', sans-serif; fill:red">y</text>'
    )
    assert chains == [("A", "B"), ("C", "sans-serif")], chains  # 样式写法不在第一个引号处截断
    assert svg_font_families(b'<svg><path d="M0 0"/></svg>') == []  # 没有文字
    assert (
        svg_font_families(b'<svg><g font-family="X"><path/></g></svg>') == []
    )  # 声明了但没 <text>：已转轮廓


def test_project_fonts_come_from_the_template_not_the_profile(tmp_path: Path):
    """字体的事实来源是项目模板的 styles.xml；核心不硬编码任何字体（H6）。
    不能对整份 XML 扫属性：w:lang 里也有 w:eastAsia="zh-CN"（语言代码，不是字体）。"""
    from docxmgr.assets import project_fonts

    _, proj = load(_svg_project(tmp_path))
    fonts = project_fonts(proj)
    assert fonts, "基准模板应登记了字体"
    assert "宋体" in fonts and "zh-cn" not in fonts, sorted(fonts)
    assert all(" " not in f or f in {"times new roman"} for f in fonts), sorted(
        fonts
    )  # 没有样式名混进来


def test_svg_font_missing_only_when_whole_chain_is_unavailable(tmp_path: Path, capsys):
    from helpers import _run

    root = _svg_project(tmp_path)
    assert _run(["-C", str(root), "lint"]) == 0  # warn 不影响退出码
    out = capsys.readouterr().out
    hits = [ln for ln in out.splitlines() if "ASSET/SVG-FONT-MISSING" in ln]
    assert len(hits) == 1, out
    assert "Comic Sans MS, 某个没有的字体" in hits[0] and "bad.svg" in hits[0], hits[0]
    assert "SimHei" not in hits[0], "链里有通用族 sans-serif：查看端一定有字可用，不报"
    for other in ("good.svg", "paths.svg", "outlined.svg"):
        assert not any(other in ln for ln in hits), f"{other} 不该有字体诊断：{hits}"
    assert "转为轮廓" in hits[0], hits[0]


def test_two_projects_with_same_named_but_different_images_do_not_cross(tmp_path: Path):
    """任务书阶段 4 过关标准："两个项目互不污染"；金样要求"同名图不会互换"。
    两个项目各有 assets/fig.svg（同名、内容不同），各自构建后嵌进 docx 的必须是自己的那份。
    转换缓存按内容哈希寻址，所以同名不同内容不会互串；产物目录也各归各。"""
    import hashlib
    import zipfile

    made = {}
    for tag, fill in (("甲", "#ff0000"), ("乙", "#0000ff")):
        root = init_project(tmp_path / tag, title=f"项目{tag}")
        (root / "assets").mkdir(exist_ok=True)
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20">'
            f'<rect width="40" height="20" fill="{fill}"/></svg>'
        )
        (root / "assets" / "fig.svg").write_text(svg, encoding="utf-8")
        (root / "body" / "01_overview.md").write_text(
            "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![图](../assets/fig.svg){#fig:a width=60mm}\n",
            encoding="utf-8",
            newline="\n",
        )
        made[tag] = (root, svg)

    # 交替构建两次：若缓存按文件名寻址，第二次会把第一次的图给第二个项目
    for _ in range(2):
        for tag, (root, _) in made.items():
            assert _run(["-C", str(root), "build"]) == 0, tag

    pngs = {}
    for tag, (root, svg) in made.items():
        docx = next((root / "build").glob("*.docx"))
        with zipfile.ZipFile(docx) as z:
            names = [n for n in z.namelist() if n.startswith("word/media/")]
            embedded_svg = [z.read(n) for n in names if n.endswith(".svg")]
            # PNG 后备才是走转换缓存的那一份——原生 SVG 直接嵌入，不经过缓存，查不出缓存串没串
            pngs[tag] = [z.read(n) for n in names if n.endswith(".png")]
        assert len(embedded_svg) == 1, (tag, embedded_svg)
        assert (
            hashlib.sha256(embedded_svg[0]).hexdigest() == hashlib.sha256(svg.encode()).hexdigest()
        ), f"项目{tag} 的 docx 里嵌的不是自己的图——同名图被互换了"
    # 红、蓝两个矩形转出的 PNG 后备必然不同；若转换缓存按文件名寻址，两边会拿到同一张
    assert pngs["甲"] and pngs["乙"], "应有 SVG 的 PNG 后备"
    assert set(pngs["甲"]).isdisjoint(pngs["乙"]), "两个项目的 PNG 后备是同一张——转换缓存互串了"
    # 产物目录各归各。两个项目的 project_id 相同（init 的默认值），所以 build/ 里有同名文件——
    # 不能拿"对方目录里有同名文件"当证据（它们各在自己的目录里）；要比内容：两份 docx 嵌的图不同，
    # 文件本身必然不同。
    (a, _), (b, _) = made.values()
    a_docx = next((a / "build").glob("*.docx"))
    b_docx = next((b / "build").glob("*.docx"))
    assert a_docx.parent != b_docx.parent and a_docx.read_bytes() != b_docx.read_bytes(), (
        "两个项目的产物被写成了同一份"
    )


def test_lfs_tracked_follows_gitattributes_pattern_rules(tmp_path: Path):
    """按 gitignore 的模式规则匹配（gitattributes 沿用同一套）：
    含 / 的模式相对 .gitattributes 所在目录，不含 / 的匹配任意层级；* 不跨 /；** 跨。
    以前只认 `*.ext`、精确文件名、相对路径三种——样例 .gitattributes 注释里推荐的
    `templates/*.docx`、`assets/generated/*.svg` 这类带目录的写法全被判成"未跟踪"，
    于是 MISSING 会给出"拉取没有用"的错误建议。"""
    p = tmp_path / "assets" / "gen" / "big.png"

    def rules(text: str) -> bool:
        (tmp_path / ".gitattributes").write_text(text, encoding="utf-8")
        return lfs_tracked(tmp_path, p)

    assert rules("assets/gen/big.png filter=lfs\n") is True  # 精确路径
    assert rules("assets/gen/*.png filter=lfs\n") is True  # 目录下的通配：* 不跨 /
    assert rules("/assets/gen/*.png filter=lfs\n") is True  # 前导 / 与不写等效
    assert rules("assets/**/*.png filter=lfs\n") is True  # ** 跨目录
    assert rules("assets/** filter=lfs\n") is True  # 目录里的一切
    assert rules("gen/*.png filter=lfs\n") is False  # 含 / 的模式锚定到根：gen/ 得在根那一层
    assert rules("assets/gen/** filter=lfs\n") is True  # 目录里的一切
    assert rules("assets/**/big.png filter=lfs\n") is True  # 中间 ** 跨零或多层
    assert rules("assets/gen/?.png filter=lfs\n") is False  # ? 只匹配单个字符，big.png 是 3 个
    assert rules("assets/gen/b??.png filter=lfs\n") is True  # ? 匹配单个非 / 字符
    assert rules("big.png filter=lfs\n") is True  # 不含 /：任意层级
    assert rules("*.png filter=lfs\n") is True
    assert rules("big.* filter=lfs\n") is True  # 扩展名通配（以前不认）
    assert (
        rules("assets/gen/big.PNG filter=lfs\n") is True
    )  # 大小写不敏感（lfs_tracked 自己的约定）
    # 不该匹配的
    assert rules("*.jpg filter=lfs\n") is False
    assert rules("other/*.png filter=lfs\n") is False  # 目录不对
    assert rules("assets/*.png filter=lfs\n") is False  # * 不跨 /：gen/ 这一层没被盖到
    assert rules("assets/gen/*.jpg filter=lfs\n") is False
    assert rules("*.png diff=text\n") is False  # 没有 filter=lfs
    assert rules("# assets/gen/*.png filter=lfs\n") is False  # 注释里的不算


def test_missing_hint_is_right_for_directory_level_lfs_rule(tmp_path: Path, capsys):
    """端到端：项目用 `assets/figs/*.png filter=lfs` 管图，一张没拉下来 → 必须建议拉取，而不是"拉取没有用"。"""
    from helpers import _run

    root = init_project(tmp_path, title="目录级 LFS")
    (root / "assets" / "figs").mkdir(parents=True, exist_ok=True)
    (root / ".gitattributes").write_text(
        "assets/figs/*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/figs/a.png){#fig:a width=100mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    code = _run(["-C", str(root), "assets", "check"])
    out = capsys.readouterr().out
    assert code == 1
    (missing,) = [ln for ln in out.splitlines() if "ASSET/MISSING" in ln]
    assert 'git lfs pull --include="assets/figs/a.png"' in missing, missing
    assert "拉取没有用" not in missing, missing


def test_same_file_referenced_many_times_reports_pointer_once(tmp_path: Path, capsys):
    """同一个 LFS 指针被 3 处引用：只报首处，并注明另在几处。以前报 3 条一模一样的 LFS-POINTER，
    每条建议同一条 pull 命令——用户拉一次就全解决，却要读三遍。缺失的图同理。
    各处的位置仍然要能查到：assets list / deps 按引用处逐行列。"""
    root = init_project(tmp_path, title="多处引用")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "p.png").write_bytes(POINTER)
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n"
        "![甲](../assets/p.png){#fig:a width=50mm}\n\n![乙](../assets/p.png){#fig:b width=50mm}\n\n"
        "![丙](../assets/p.png){#fig:c width=50mm}\n\n![缺](../assets/gone.png){#fig:d width=50mm}\n\n"
        "![又缺](../assets/gone.png){#fig:e width=50mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "assets", "check"]) == 1
    out = capsys.readouterr().out
    pointers = [ln for ln in out.splitlines() if "ASSET/LFS-POINTER" in ln]
    missing = [ln for ln in out.splitlines() if "ASSET/MISSING" in ln]
    assert len(pointers) == 1, pointers
    assert "另在 2 处引用" in pointers[0] and ":5 " in pointers[0], pointers[0]  # 首处 + 另有几处
    assert len(missing) == 1, missing
    assert "另在 1 处引用" in missing[0], missing[0]
    assert "1 error" in out or "2 error" in out  # 摘要按文件数计，不按引用处重复计
    # 引用处的完整清单仍可查
    assert _run(["--format", "json", "-C", str(root), "assets", "deps"]) == 0
    used = {a["path"]: a["used_by"] for a in json.loads(capsys.readouterr().out)["assets"]}
    assert [u["line"] for u in used["assets/p.png"]] == [5, 7, 9]
    assert [u["line"] for u in used["assets/gone.png"]] == [11, 13]


def test_build_with_asset_error_keeps_previous_good_artifact(tmp_path: Path, capsys):
    """H9：错误时不覆盖上一次有效产物。

    实测过的缺陷：先正常构建（2 张图），把一张图换成 LFS 指针再 build → 退出 1，但 build/ 里的
    产物被换成缺图的版本。build 只在配置阶段拦 error；渲染阶段攒下的资产 error 到写盘时没人看。"""
    import zipfile

    root = init_project(tmp_path, title="保留好产物")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.png").write_bytes(_png())
    (root / "assets" / "b.png").write_bytes(_png())
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.png){#fig:a width=80mm}\n\n"
        "![乙](../assets/b.png){#fig:b width=80mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "build"]) == 0
    capsys.readouterr()
    docx = next((root / "build").glob("*.docx"))
    good = docx.read_bytes()
    with zipfile.ZipFile(docx) as z:
        assert z.read("word/document.xml").decode().count("<w:drawing") == 2

    # 一张图变成 LFS 指针
    (root / "assets" / "a.png").write_bytes(POINTER)
    code = _run(["-C", str(root), "build"])
    captured = capsys.readouterr()
    out = captured.out + captured.err  # "未构建…"走 stderr，诊断走 stdout
    assert code == 1 and "ASSET/LFS-POINTER" in out, out
    assert "未构建" in out and "产物未写出" in out, out  # 没写出产物就别说"构建完成"
    assert "构建完成" not in out, out
    assert docx.read_bytes() == good, "上一次的有效产物被覆盖了（H9）"
    assert not list((root / "build").glob("*.tmp*")), "临时文件残留"

    # 缺失同理
    (root / "assets" / "a.png").unlink()
    assert _run(["-C", str(root), "build"]) == 1
    capsys.readouterr()
    assert docx.read_bytes() == good

    # --keep-going 明确要求时才强制写出（缺图的版本）
    assert _run(["-C", str(root), "build", "--keep-going"]) == 1
    capsys.readouterr()
    assert docx.read_bytes() != good, "--keep-going 应强制写出"


def test_verify_build_does_not_certify_a_stale_artifact(tmp_path: Path, capsys):
    """构建失败时 build/ 里留着上一次的产物：verify --build 不能拿它说"docx 级通过"。
    阶段 3 修过 PDF 那一侧的同类问题；H9 修复后 docx 这一侧也要守住。"""
    root = init_project(tmp_path, title="不验旧产物")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.png").write_bytes(POINTER)
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.png){#fig:a width=80mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    # 先用 --keep-going 放一个"旧产物"在 build/ 里
    assert _run(["-C", str(root), "build", "--keep-going"]) == 1
    capsys.readouterr()
    assert next((root / "build").glob("*.docx")).is_file()

    code = _run(["-C", str(root), "verify", "--build", "--levels", "source,docx"])
    out = capsys.readouterr().out
    assert code == 1, out
    assert "已验证级别：source" in out and "source, docx" not in out, out
    assert "docx 级（构建产物" in out, out
    assert "不存在；加 --build" not in out, "用户明明加了 --build，这话是误导"


def test_low_resolution_threshold_comes_from_profile(tmp_path: Path, capsys):
    """栅格图的最低有效 dpi 由 profile 的 [assets.raster] min_dpi 决定，不是写死的常量。
    以前是常量 150，profile 里写什么都不生效（且 raster_min_dpi 其实是 SVG 的参数，张冠李戴）。
    诊断要写明阈值与来源，用户才知道怎么调。"""
    from helpers import _run

    root = init_project(tmp_path, title="阈值")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.png").write_bytes(_png(1000, 600))  # 120 mm 宽下约 212 dpi
    # LOW-RESOLUTION 按清单登记的显示宽度算有效 dpi（没登记 width_mm 不判）
    (root / "assets.toml").write_text(
        'schema_version = 1\n\n[[assets]]\nid = "fig-a"\npath = "assets/a.png"\n'
        'license = "proprietary"\nwidth_mm = "120"\n',
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.png){#fig:a width=120mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    # 默认 150：212 dpi 不报
    assert _run(["-C", str(root), "lint"]) == 0
    capsys.readouterr()
    # 项目换用自己的 profile（把内置的复制一份、把阈值提到 300）：212 dpi 要报，且说清阈值与来源。
    # 阈值是 profile 的配置，放 profile 层；document.toml 的 [overrides] 不开放它。
    import importlib.resources

    builtin = (
        importlib.resources.files("docxmgr.data.profiles")
        .joinpath("zh-technical-report.toml")
        .read_text(encoding="utf-8")
    )
    assert "[assets.svg]" in builtin
    custom = root / "my-profile.toml"
    custom.write_text(
        builtin.replace("[assets.svg]", "[assets.raster]\nmin_dpi = 300\n\n[assets.svg]"),
        encoding="utf-8",
        newline="\n",
    )
    m = root / "document.toml"
    m.write_text(
        m.read_text(encoding="utf-8").replace(
            'name = "zh-technical-report"', 'path = "my-profile.toml"'
        ),
        encoding="utf-8",
        newline="\n",
    )
    code = _run(["-C", str(root), "lint"])
    out = capsys.readouterr().out
    (low,) = [ln for ln in out.splitlines() if "ASSET/LOW-RESOLUTION" in ln]
    assert "212" in low and "300" in low, low
    assert "profile" in low or "document.toml" in low, f"阈值来源要写明：{low}"
    assert code == 0  # warn 不改退出码


def test_need_pull_includes_missing_files_tracked_by_lfs(tmp_path: Path, capsys):
    """assets check 对"缺失但在 LFS 规则里"的图建议 git lfs pull；assets deps 的 need_pull /
    pull_command 以前却只收指针——两个子命令自相矛盾。现在都要收：拉一次解决两类问题。"""
    from helpers import _run

    root = init_project(tmp_path, title="待补拉")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "p.png").write_bytes(POINTER)
    (root / ".gitattributes").write_text(
        "*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/p.png){#fig:a width=50mm}\n\n"
        "![乙](../assets/gone.png){#fig:b width=50mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["--format", "json", "-C", str(root), "assets", "deps"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["need_pull"] == ["assets/gone.png", "assets/p.png"], data["need_pull"]
    assert data["pull_command"] == 'git lfs pull --include="assets/gone.png,assets/p.png"'
    by = {a["path"]: a["state"] for a in data["assets"]}
    assert by == {"assets/p.png": "pointer", "assets/gone.png": "missing"}


def test_pointer_size_uses_fitting_unit(tmp_path: Path, capsys):
    """本体 9993 B 以前显示"0.0 MB"——完全没用的信息。按大小选单位：B / kB / MB。"""
    from helpers import _run

    root = init_project(tmp_path, title="大小")
    (root / "assets").mkdir(exist_ok=True)
    sizes = {"s.png": 9993, "m.png": 482130, "l.png": 7_341_003_200}
    lines = []
    for i, (name, size) in enumerate(sizes.items()):
        (root / "assets" / name).write_bytes(
            b"version https://git-lfs.github.com/spec/v1\noid sha256:"
            + bytes(f"{i:02x}" * 32, "ascii")
            + f"\nsize {size}\n".encode()
        )
        lines.append(f"![{name}](../assets/{name}){{#fig:{i} width=40mm}}")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n" + "\n\n".join(lines) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "assets", "check"]) == 1
    out = capsys.readouterr().out
    got = {name: re.search(rf"{name}.*?本体 ([^，(（]+)", out).group(1) for name in sizes}
    assert got["s.png"] == "10.0 kB", got  # 9993 B
    assert got["m.png"] == "482.1 kB", got
    assert got["l.png"] == "7.3 GB", got
    assert "0.0 MB" not in out


def test_assets_check_config_error_exits_3(tmp_path: Path, capsys):
    """配置错的退出码约定是 3（lint / build / assets list / deps 都是 3）；assets check 以前是 1。"""
    from helpers import _run

    root = init_project(tmp_path, title="配置错")
    m = root / "document.toml"
    m.write_text(
        m.read_text(encoding="utf-8").replace('role = "body"', 'role = "no-such-role"', 1),
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "assets", "check"]) == 3
    assert "CFG/" in capsys.readouterr().out


def test_part_filter_does_not_report_other_parts_assets_as_unused(tmp_path: Path, capsys):
    """--part 只看一个部件时，"清单里谁没人用"这个问题没法回答（别的部件没看）。
    以前把别的部件正在引用的图报成"登记但没人引用"+ ASSET/UNUSED——用户可能据此把一张
    正在用的图从清单删掉。现在 --part 下不判 UNUSED，并说明只看了所选部件。"""
    from helpers import _run

    root = init_project(tmp_path, title="按部件看")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "x.png").write_bytes(_png())
    (root / "assets" / "y.png").write_bytes(_png())
    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        '[[assets]]\nid = "fig-x"\npath = "assets/x.png"\nlicense = "proprietary"\n\n'
        '[[assets]]\nid = "fig-y"\npath = "assets/y.png"\nlicense = "proprietary"\n',
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/x.png){#fig:a width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    (root / "appendix" / "a_checklist.md").write_text(
        "# 附录 {#sec:c}\n\n![乙](../assets/y.png){#fig:b width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    # 全项目：两张图都有人用
    assert _run(["-C", str(root), "assets", "check"]) == 0
    assert "UNUSED" not in capsys.readouterr().out
    # 只看正文：不能说 fig-y 没人用
    assert _run(["-C", str(root), "assets", "check", "--part", "ch-overview"]) == 0
    out = capsys.readouterr().out
    assert "ASSET/UNUSED" not in out, out
    assert "fig-y" not in out, out
    assert "只看了所选部件" in out, out  # 明说没判 UNUSED
    assert _run(["-C", str(root), "assets", "list", "--part", "ch-overview"]) == 0
    out = capsys.readouterr().out
    assert "没人引用" not in out and "fig-y" not in out, out
    assert "只看了所选部件" in out, out
    assert (
        _run(["--format", "json", "-C", str(root), "assets", "deps", "--part", "ch-overview"]) == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["registered_unused"] == [], data["registered_unused"]


def test_part_filter_on_a_part_without_source_says_so(tmp_path: Path, capsys):
    """--part toc：toc 没有 Markdown 源文件，不是"没有匹配到任何部件"。"""
    from helpers import _run

    root = init_project(tmp_path, title="无源部件")
    code = _run(["-C", str(root), "assets", "list", "--part", "toc"])
    err = capsys.readouterr().err
    assert code == 3
    assert "没有 Markdown 源文件" in err, err
    assert "没有匹配到任何部件" not in err, err


def _template_as_pointer(root: Path) -> Path:
    """把项目的基准模板换成 LFS 指针（oid / size 取自原文件）。"""
    tpl = root / "templates" / "base.docx"
    orig = tpl.read_bytes()
    import hashlib

    tpl.write_bytes(
        b"version https://git-lfs.github.com/spec/v1\n"
        + f"oid sha256:{hashlib.sha256(orig).hexdigest()}\n".encode()
        + f"size {len(orig)}\n".encode()
    )
    return tpl


def test_template_that_is_an_lfs_pointer_is_reported_not_crashed(tmp_path: Path, capsys):
    """基准模板进 LFS 是任务书明确允许的；只剩指针是"缺资产"的第一等场景。
    以前 lint 直接崩（退出 5，zipfile.BadZipFile——它不是 OSError，project_fonts 没接住），
    build / check 则报"母版被替换或损坏"，把人引向错误的方向。现在：不崩、如实说是 LFS 指针、
    给最小补拉建议。"""
    from helpers import _run

    root = init_project(tmp_path, title="模板指针")
    (root / ".gitattributes").write_text(
        "templates/*.docx filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    _template_as_pointer(root)
    for args in (["lint"], ["assets", "check"], ["build"]):
        capsys.readouterr()
        code = _run(["-C", str(root), *args])
        out = capsys.readouterr().out
        assert code == 3, f"{args}：配置错应退出 3，实际 {code}\n{out}"
        assert "内部错误" not in out and "BadZipFile" not in out, out
    out = capsys.readouterr().out
    assert _run(["-C", str(root), "lint"]) == 3
    out = capsys.readouterr().out
    (ptr,) = [ln for ln in out.splitlines() if "CFG/TEMPLATE-LFS-POINTER" in ln]
    assert "templates/base.docx" in ptr, ptr
    assert 'git lfs pull --include="templates/base.docx"' in ptr, ptr  # 最小补拉
    assert "母版被替换" not in out, "真实原因是 LFS 指针，别说成母版被换"


def test_low_resolution_uses_width_from_markdown_attribute(tmp_path: Path, capsys):
    """显示宽度写在 Markdown 的 {width=…} 里时也用来算有效 dpi——以前只认清单登记的 width_mm，
    没登记的图完全不查，而多数人只在 Markdown 里写宽度。
    同一张图被不同宽度引用时按每个引用处判（宽的更容易不够）。"""
    from helpers import _run

    root = init_project(tmp_path, title="Markdown 宽度")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.png").write_bytes(_png(300, 200))  # 300 px 宽
    (root / "assets" / "b.png").write_bytes(_png(300, 200))
    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        # a 没登记 width_mm：只能靠 Markdown 的属性
        '[[assets]]\nid = "fig-a"\npath = "assets/a.png"\nlicense = "proprietary"\n\n'
        # b 登记了 width_mm = 50，但 Markdown 引用处写的是 100：以引用处为准
        '[[assets]]\nid = "fig-b"\npath = "assets/b.png"\nlicense = "proprietary"\nwidth_mm = "50"\n',
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n"
        "![甲](../assets/a.png){#fig:a width=40mm}\n\n"  # 300 px @ 40 mm ≈ 190 dpi：够
        "![乙](../assets/a.png){#fig:b width=100mm}\n\n"  # 300 px @ 100 mm ≈ 76 dpi：不够
        "![丙](../assets/b.png){#fig:c width=100mm}\n",  # Markdown 100 mm 压过清单的 50：76 dpi 不够
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "lint"]) == 0  # warn 不改退出码
    out = capsys.readouterr().out
    lows = [ln for ln in out.splitlines() if "ASSET/LOW-RESOLUTION" in ln]
    assert len(lows) == 2, lows
    assert any(
        ":7 " in ln and "fig-a" in ln and "76 dpi" in ln and "100 mm" in ln for ln in lows
    ), lows
    assert any(":9 " in ln and "fig-b" in ln and "100 mm" in ln for ln in lows), lows
    assert not any(":5 " in ln for ln in lows), "40 mm 那处够用，不该报"
    # 归因要说对：这两处的宽度都来自 Markdown 的 {width=…}（清单没给 a 登记 width_mm；
    # 给 b 登记了 50 但 Markdown 写了 100，以 Markdown 为准）。以前这条断言写成
    # "Markdown" in … or "width" in …，永远为真——加空格的那次改动把归因改坏了它都没红。
    for ln in lows:
        assert "显示宽度来自 Markdown 的 width" in ln, ln
    assert not any("清单的 width_mm" in ln for ln in lows), lows
    # 对照：Markdown 没写宽度、只有清单登记了 width_mm 时，归因才是清单
    (root / "assets.toml").write_text(
        'schema_version = 1\n\n[[assets]]\nid = "fig-b"\npath = "assets/b.png"\nlicense = "proprietary"\n'
        'width_mm = "100"\n',  # 300 px @100 mm ≈ 76 dpi：不够（50 mm 时约 152 dpi，刚好够）
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![乙](../assets/b.png){#fig:b}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "lint"]) == 0
    out = capsys.readouterr().out
    (low,) = [ln for ln in out.splitlines() if "ASSET/LOW-RESOLUTION" in ln]
    assert "100 mm" in low and "显示宽度来自 清单的 width_mm" in low, low


def _ptr_project(tmp_path: Path) -> Path:
    """一张 LFS 指针 + 一张缺失（*.png 走 LFS）：list / check / deps 都有东西可输出。"""
    root = init_project(tmp_path, title="输出")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "p.png").write_bytes(POINTER)
    (root / ".gitattributes").write_text(
        "*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/p.png){#fig:a width=50mm}\n\n"
        "![乙](../assets/gone.png){#fig:b width=50mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    # 覆盖 init 自带的清单（它登记了 fig-arch → sample.svg，在这里没人用，会多出一条 UNUSED）
    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        '[[assets]]\nid = "fig-p"\npath = "assets/p.png"\nlicense = "proprietary"\n\n'
        '[[assets]]\nid = "fig-gone"\npath = "assets/gone.png"\nlicense = "proprietary"\n',
        encoding="utf-8",
        newline="\n",
    )
    return root


def test_assets_json_outputs_differ_by_subcommand(tmp_path: Path, capsys):
    """三个子命令的 --format json 以前逐字相同（都带全部字段）。各自成形：
    list = 引用关系；check = 诊断；deps = 依赖清单 + 补拉命令。"""
    from helpers import _run

    root = _ptr_project(tmp_path)
    outs = {}
    for sub in ("list", "check", "deps"):
        capsys.readouterr()
        _run(["--format", "json", "-C", str(root), "assets", sub])
        outs[sub] = json.loads(capsys.readouterr().out)
    assert len({json.dumps(o, sort_keys=True) for o in outs.values()}) == 3, (
        "三个子命令的输出不该相同"
    )
    # list：谁引用了什么，没有补拉命令
    assert [a["path"] for a in outs["list"]["assets"]] == ["assets/gone.png", "assets/p.png"]
    assert "pull_command" not in outs["list"] and "need_pull" not in outs["list"]
    # check：诊断，没有依赖清单
    assert {d["rule_id"] for d in outs["check"]["diagnostics"]} == {
        "ASSET/LFS-POINTER",
        "ASSET/MISSING",
    }
    assert "assets" not in outs["check"] and "pull_command" not in outs["check"]
    # deps：清单 + 补拉命令；不重复诊断
    assert outs["deps"]["need_pull"] == ["assets/gone.png", "assets/p.png"]
    assert outs["deps"]["pull_command"] == 'git lfs pull --include="assets/gone.png,assets/p.png"'
    assert outs["deps"]["diagnostics"] == []


def test_assets_list_and_deps_output_survives_quiet(tmp_path: Path, capsys):
    """--quiet 压的是提示行，不是结果。list 的依赖清单、deps 的补拉命令是结果——
    以前全是 note()，被压得一行不剩。"""
    from helpers import _run

    root = _ptr_project(tmp_path)
    assert _run(["--quiet", "-C", str(root), "assets", "list"]) == 0
    out = capsys.readouterr().out
    assert "assets/p.png" in out and "assets/gone.png" in out, out
    assert _run(["--quiet", "-C", str(root), "assets", "deps"]) == 0
    out = capsys.readouterr().out
    assert 'git lfs pull --include="assets/gone.png,assets/p.png"' in out, out


def test_assets_github_format_falls_back_to_text_for_list_and_deps(tmp_path: Path, capsys):
    """GitHub Actions 格式只对诊断有意义（check 的 ::error 注解与 lint 一致）。
    list / deps 没有诊断可标注——以前输出为空；现在退回文本，别让 CI 日志里一片空白。"""
    from helpers import _run

    root = _ptr_project(tmp_path)
    assert _run(["--format", "github", "-C", str(root), "assets", "check"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("::error file=body/01_overview.md,line=5::title=ASSET/LFS-POINTER"), out
    assert _run(["--format", "github", "-C", str(root), "assets", "list"]) == 0
    out = capsys.readouterr().out
    assert "assets/p.png" in out, out
    assert _run(["--format", "github", "-C", str(root), "assets", "deps"]) == 0
    out = capsys.readouterr().out
    assert "git lfs pull" in out, out


def _embed_project(tmp_path: Path, embed: str | None) -> Path:
    root = init_project(tmp_path, title=f"embed-{embed}")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40">'
        '<rect width="80" height="40" fill="#07c"/></svg>',
        encoding="utf-8",
    )
    (root / "assets.toml").write_text(
        'schema_version = 1\n\n[[assets]]\nid = "fig-a"\npath = "assets/a.svg"\nlicense = "proprietary"\n'
        + (f'embed = "{embed}"\n' if embed else "")
        + 'media_type = "image/svg+xml"\n',
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.svg){#fig:a width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    return root


def _embedded(docx: Path) -> tuple[int, int, str]:
    """(svgBlip 次数, PNG 后备数, 图的扩展名 blip 指向)"""
    import zipfile

    with zipfile.ZipFile(docx) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
    import re

    targets = re.findall(r'Target="(media/[^"]+)"', rels)
    return xml.count("asvg:svgBlip"), sum(t.endswith(".png") for t in targets), ",".join(targets)


def test_manifest_embed_png_is_honored(tmp_path: Path):
    """清单写 embed = "png"：只嵌 PNG，不写 asvg:svgBlip（兼容 WPS / 旧版 Word 的场合）。
    以前渲染层根本不读清单，embed="png" 照样原生嵌入——用户以为转了 PNG，其实没有。"""
    from helpers import _run

    png_only = _embed_project(tmp_path / "png", "png")
    assert _run(["-C", str(png_only), "build"]) == 0
    blips, pngs, targets = _embedded(next((png_only / "build").glob("*.docx")))
    assert blips == 0, "embed=png 不该有 svgBlip"
    assert pngs == 1 and targets.endswith(".png"), targets
    # media 里也不该留 .svg（PNG-only 的产物里带着 SVG 没有意义）
    import zipfile

    assert not [
        n
        for n in zipfile.ZipFile(next((png_only / "build").glob("*.docx"))).namelist()
        if n.endswith(".svg")
    ]


def test_manifest_embed_native_or_unset_keeps_svg_blip(tmp_path: Path):
    """embed = "native" 或没写：原生 SVG + PNG 后备（现有行为）。"""
    from helpers import _run

    for tag, embed in (("native", "native"), ("unset", None)):
        root = _embed_project(tmp_path / tag, embed)
        assert _run(["-C", str(root), "build"]) == 0
        blips, pngs, targets = _embedded(next((root / "build").glob("*.docx")))
        assert blips == 1 and pngs == 1 and targets.endswith(".svg"), (tag, blips, pngs, targets)


def test_manifest_fallback_supplies_the_approved_png(tmp_path: Path, capsys):
    """fallback = "<asset ID>"：项目预先审过的 PNG 后备（任务书："经批准高分辨率 PNG 或其他后备"）。
    以前只校验引用完整性，渲染时照旧自动转——用户准备的那张审过的图根本没被用上。
    现在声明了 fallback 就用它，不再自动转；fallback 指向的文件缺失则如实报，不悄悄换成自动转。"""
    import zipfile

    from helpers import _run

    root = init_project(tmp_path / "fb", title="fallback")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40"/>', encoding="utf-8"
    )
    (root / "assets" / "a-fallback.png").write_bytes(_png(640, 320))
    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        '[[assets]]\nid = "fig-a"\npath = "assets/a.svg"\nlicense = "proprietary"\n'
        'fallback = "fig-a-png"\n\n'
        '[[assets]]\nid = "fig-a-png"\npath = "assets/a-fallback.png"\nlicense = "proprietary"\n',
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.svg){#fig:a width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "build"]) == 0
    capsys.readouterr()
    with zipfile.ZipFile(next((root / "build").glob("*.docx"))) as z:
        media = {n: z.read(n) for n in z.namelist() if n.startswith("word/media/")}
    pngs = [v for n, v in media.items() if n.endswith(".png")]
    assert len(pngs) == 1 and pngs[0] == _png(640, 320), (
        "后备应是清单指定的那张（640×320），不是自动转的"
    )
    # fallback 那张自己不该被当成"没人用"
    assert _run(["-C", str(root), "assets", "check"]) == 0
    out = capsys.readouterr().out
    assert "fig-a-png" not in out, out


def test_manifest_fallback_missing_file_is_reported(tmp_path: Path, capsys):
    """fallback 指向的文件不在：报 ASSET/MISSING 指向 fallback 那条，不悄悄退回自动转。"""
    from helpers import _run

    root = init_project(tmp_path / "fbmiss", title="fallback 缺")
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "a.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40"/>', encoding="utf-8"
    )
    (root / "assets.toml").write_text(
        "schema_version = 1\n\n"
        '[[assets]]\nid = "fig-a"\npath = "assets/a.svg"\nlicense = "proprietary"\n'
        'fallback = "fig-a-png"\n\n'
        '[[assets]]\nid = "fig-a-png"\npath = "assets/a-fallback.png"\nlicense = "proprietary"\n',
        encoding="utf-8",
        newline="\n",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.svg){#fig:a width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "lint"]) == 1
    out = capsys.readouterr().out
    miss = [ln for ln in out.splitlines() if "ASSET/MISSING" in ln]
    assert miss and "a-fallback.png" in miss[0] and "fig-a-png" in miss[0], out
    assert "fallback" in miss[0], miss[0]


def test_lfs_tracked_honors_nested_gitattributes_and_unsetting(tmp_path: Path):
    """git 的规则：后面的覆盖前面的；更深层目录的 .gitattributes 优先于上层的；`-filter` 取消。
    以前只读项目根那一份，也不认取消行——用户按 git 的语义配好了，工具却给出相反的建议。"""
    p = tmp_path / "assets" / "gen" / "big.png"
    p.parent.mkdir(parents=True)

    def write(root_rules: str | None, nested_rules: str | None) -> bool:
        (tmp_path / ".gitattributes").write_text(root_rules or "", encoding="utf-8")
        nested = tmp_path / "assets" / ".gitattributes"
        if nested_rules is None:
            nested.unlink(missing_ok=True)
        else:
            nested.write_text(nested_rules, encoding="utf-8")
        return lfs_tracked(tmp_path, p)

    # 子目录的 .gitattributes 单独生效（根的那份没提 png）
    assert write("# 根的规则没提 png\n", "*.png filter=lfs diff=lfs merge=lfs -text\n") is True
    # 同一文件两边说法相反：更深的（assets/）说了算
    assert write("*.png -filter\n", "*.png filter=lfs diff=lfs merge=lfs -text\n") is True
    assert write("*.png filter=lfs diff=lfs merge=lfs -text\n", "*.png -filter\n") is False
    # 同一份文件里后面的覆盖前面的：先开 LFS、再对这一个文件取消
    assert (
        write("*.png filter=lfs diff=lfs merge=lfs -text\nassets/gen/big.png -filter\n", None)
        is False
    )
    # 反过来：先全局取消、再对这一个文件开
    assert (
        write("*.png -filter\nassets/gen/big.png filter=lfs diff=lfs merge=lfs -text\n", None)
        is True
    )
    # 取消行只盖到它写的那一个文件
    q = tmp_path / "assets" / "other.png"
    (tmp_path / ".gitattributes").write_text(
        "*.png filter=lfs diff=lfs merge=lfs -text\nassets/gen/big.png -filter\n", encoding="utf-8"
    )
    assert lfs_tracked(tmp_path, p) is False and lfs_tracked(tmp_path, q) is True


def test_lfs_patterns_cache_does_not_confuse_equal_size_rewrites(tmp_path: Path):
    """同一份 .gitattributes 被原地改写成大小相同、内容相反的版本，结论必须跟着内容走。

    以前缓存键是（路径, 大小, mtime）：Windows 上两次写入可以落在同一个时间戳刻度里，三个键全相同，
    缓存把上一版的解析结果当成本次的，"该不该 git lfs pull"给出相反的建议——整套测试偶尔红一两条，
    单跑又绿。键里带上内容后不再可能撞。
    """
    on = "*.png filter=lfs\n"
    off = "*.png -filter   \n"
    assert len(on) == len(off), "两份必须一样大，这条测试才有检验力"
    p = tmp_path / "assets" / "gen" / "big.png"
    p.parent.mkdir(parents=True)
    ga = tmp_path / ".gitattributes"
    wrong = 0
    for i in range(300):
        want = i % 2 == 0
        ga.write_text(on if want else off, encoding="utf-8")
        if lfs_tracked(tmp_path, p) is not want:
            wrong += 1
    assert wrong == 0, f"{wrong} 次返回了与内容相反的结论"


def test_missing_hint_follows_nested_gitattributes(tmp_path: Path, capsys):
    """端到端：项目用 assets/.gitattributes 把 figs/ 下的图交给 LFS，缺一张 → 建议拉取。"""
    from helpers import _run

    root = init_project(tmp_path, title="嵌套 gitattributes")
    (root / "assets" / "figs").mkdir(parents=True, exist_ok=True)
    (root / "assets" / ".gitattributes").write_text(
        "figs/*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8"
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/figs/a.png){#fig:a width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "assets", "check"]) == 1
    out = capsys.readouterr().out
    (miss,) = [ln for ln in out.splitlines() if "ASSET/MISSING" in ln]
    assert 'git lfs pull --include="assets/figs/a.png"' in miss, miss


def test_path_base_root_is_honored_by_both_layers(tmp_path: Path):
    """ADR 008 O1（实测坐实的假绿）：清单 assets.path_base = "root" 时，对账层按项目根解析
    （图"就绪"），渲染层却一律按 .md 所在目录解析、找不到就静默跳过——lint / build 退出 0，
    DOCX 里一张图都没有。根因是两层各写一份路径解析。现在两层共用同一个函数。"""
    import zipfile

    from helpers import _run

    root = init_project(tmp_path, title="path_base root")
    (root / "pics").mkdir()
    (root / "pics" / "a.png").write_bytes(_png(1200, 800))
    m = root / "document.toml"
    lines = m.read_bytes().replace(b"\r\n", b"\n").decode("utf-8").split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith("path_base = "):
            lines[i] = 'path_base = "root"'
    m.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](pics/a.png){#fig:a width=80mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "lint"]) == 0
    assert _run(["-C", str(root), "build"]) == 0
    with zipfile.ZipFile(next((root / "build").glob("*.docx"))) as z:
        n = z.read("word/document.xml").decode().count("<w:drawing")
    assert n == 1, f"图丢了：DOCX 里只有 {n} 张图（两层对路径的解析不一致）"


def test_path_base_file_still_works(tmp_path: Path):
    """默认 path_base = "file"（相对 .md）不受影响。"""
    import zipfile

    from helpers import _run

    root = init_project(tmp_path, title="path_base file")
    (root / "assets").mkdir(exist_ok=True)  # 骨架自带 assets/
    (root / "assets" / "a.png").write_bytes(_png(1200, 800))
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/a.png){#fig:a width=80mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "build"]) == 0
    with zipfile.ZipFile(next((root / "build").glob("*.docx"))) as z:
        assert z.read("word/document.xml").decode().count("<w:drawing") == 1


def test_unsupported_extension_is_reported_even_if_content_is_fine(tmp_path: Path, capsys):
    """ADR 008 O2（假绿）：x.gif 实为 PNG——对账层按内容判为 image/png 不报，渲染层按扩展名跳过，
    build 退出 0 而图丢了。内容认得出也救不了：渲染层只认扩展名，所以要报 UNSUPPORTED-FORMAT。"""
    from helpers import _run

    root = init_project(tmp_path, title="扩展名")
    (root / "assets" / "x.gif").write_bytes(_png(1200, 800))
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![甲](../assets/x.gif){#fig:a width=80mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "lint"]) == 1
    (uns,) = [ln for ln in capsys.readouterr().out.splitlines() if "UNSUPPORTED-FORMAT" in ln]
    assert "x.gif" in uns and "实际内容 image/png" in uns, uns
    assert "把扩展名改成 .png" in uns, uns


def test_unsafe_svg_is_caught_by_precheck_not_only_build(tmp_path: Path, capsys):
    """ADR 008 O3（假绿）：含脚本的 SVG 以前只在 build 报，lint / assets check 退出 0——
    预检对 SVG 安全是假绿。这两条读字节即可判，不是"转换时才知道"，归对账层。"""
    from helpers import _run

    root = init_project(tmp_path, title="不安全 SVG")
    (root / "assets" / "evil.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8"
    )
    (root / "assets" / "ext.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
        '<image xlink:href="https://example.invalid/x.png"/></svg>',
        encoding="utf-8",
    )
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n![坏](../assets/evil.svg){#fig:a width=60mm}\n\n"
        "![外](../assets/ext.svg){#fig:b width=60mm}\n",
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "lint"]) == 1
    out = capsys.readouterr().out
    assert sum("ASSET/SVG-UNSAFE" in ln for ln in out.splitlines()) == 1, out
    assert sum("ASSET/SVG-EXTERNAL" in ln for ln in out.splitlines()) == 1, out
    assert _run(["-C", str(root), "assets", "check"]) == 1
    # build 不再重复报（单一来源）
    capsys.readouterr()  # 清掉上一轮 lint 的输出，只看 build 自己的
    assert _run(["-C", str(root), "build"]) == 1
    out = capsys.readouterr().out
    assert sum("ASSET/SVG-UNSAFE" in ln for ln in out.splitlines()) == 1, out


def test_lfs_tracked_reads_gitattributes_in_the_files_own_directory(tmp_path: Path):
    """文件**自己所在目录**里的 .gitattributes 也要读——那是用户最常放的位置。
    off-by-one：循环先查 d 再下钻，最后一级（文件所在目录）从没被检查过。
    上一条测试只覆盖了高一层（assets/.gitattributes），所以没抓住。"""
    p = tmp_path / "assets" / "gen" / "big.png"
    p.parent.mkdir(parents=True)
    root_ga = tmp_path / ".gitattributes"
    own_ga = tmp_path / "assets" / "gen" / ".gitattributes"

    root_ga.write_text("# 根没规则\n", encoding="utf-8")
    own_ga.write_text("*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    assert lfs_tracked(tmp_path, p) is True, "文件所在目录开了 LFS：应建议拉取"

    root_ga.write_text("*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    own_ga.write_text("big.png -filter\n", encoding="utf-8")
    assert lfs_tracked(tmp_path, p) is False, "更深的目录取消了：应说补上文件"

    root_ga.write_text("*.png -filter\n", encoding="utf-8")
    own_ga.write_text("*.png filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    assert lfs_tracked(tmp_path, p) is True, "更深的目录开了：应建议拉取"

    # 文件直接在根下：根那份就是它"所在目录"的
    root_ga.write_text("big.png filter=lfs\n", encoding="utf-8")
    assert lfs_tracked(tmp_path, tmp_path / "big.png") is True
