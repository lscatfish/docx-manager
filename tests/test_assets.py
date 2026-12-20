"""阶段 4：资源清单 ↔ 磁盘 ↔ Markdown 对账；缺对象的失败模拟（任务书 brief.md:122）。

"文件存在"不等于"文件是本体"：LFS 指针也存在。缺对象时必须报 asset ID、路径、预期类别和
最小补拉建议（brief.md:85），不给"文件存在"就算通过。
"""

from __future__ import annotations

import json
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
    good = _png()
    (root / "assets" / "good.png").write_bytes(good)
    (root / "assets" / "photo.png").write_bytes(POINTER)  # LFS 指针
    (root / "assets" / "fake.png").write_bytes(_minimal_jpeg())  # 叫 .png 实为 JPEG
    (root / "assets" / "tiny.png").write_bytes(_png(20, 10))  # 低分辨率
    (root / "assets" / "chart.png").write_bytes(_png())  # 登记的 sha256 故意不对
    (root / "assets" / "orphan.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8"
    )
    (root / "assets" / "stray.png").write_bytes(_png(400, 300))  # 未登记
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
    (low,) = got["ASSET/LOW-RESOLUTION"]
    assert "4 dpi" in low.message and "20×10 px" in low.message, low.message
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
    """截断的 JPEG：对账层只看文件头看不出截断，嵌入时才知道。以前异常穿到顶层，退出 5。"""
    root = _project(tmp_path)
    code = _run(["-C", str(root), "build"])
    out = capsys.readouterr().out
    assert code == 1, f"应是'有 error'退出 1，实际 {code}\n{out}"
    assert "ASSET/CONVERT-FAILED" in out and "broken.png" in out, out
    assert "内部错误" not in out
    assert (root / "build").is_dir() and any((root / "build").glob("*.docx")), (
        "其它图与正文照常生成"
    )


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
    (root / "assets" / "a.png").write_bytes(_png())
    import hashlib

    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n![甲](../assets/a.png){#fig:a width=100mm}\n", encoding="utf-8"
    )
    (root / "assets.toml").write_text(
        f'schema_version = 1\n\n[[assets]]\nid = "fig-a"\npath = "assets/a.png"\n'
        f'sha256 = "{hashlib.sha256(_png()).hexdigest()}"\nlicense = "CC-BY-4.0"\nsource = "self-drawn"\n',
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
