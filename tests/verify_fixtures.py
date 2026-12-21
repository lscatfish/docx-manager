"""verify 新测试的共用材料：改了样式名的模板项目、合成 PDF、改产物 XML 的小工具。

都是合成内容（H5）：样式名、正文、图片、文献条目都是为测试现编的。
"""

from __future__ import annotations

import hashlib
import importlib.resources
import struct
import tomllib
import zipfile
import zlib
from pathlib import Path

import tomli_w

from docxmgr.diagnostics import Collector
from docxmgr.project import load_project
from docxmgr.template.build import build_docx

# 内置基准模板的样式名 → 全然不同的中文名。与内置名字一个都不重合，H6 守门测试里的"核心不认内置样式名"
# 就靠它做反面教材：verify 若还写死 BodyText / FigureCaption，在这个项目上什么都认不出来。
RENAMES = {
    "Body Text": "报告正文",
    "Heading 1": "一级标题",
    "Heading 2": "二级标题",
    "Heading 3": "三级标题",
    "Heading 4": "四级标题",
    "Part Heading": "部件标题",
    "Figure": "插图",
    "Figure Caption": "图题",
    "Figure Subcaption": "子图题",
    "Table Caption": "表题",
    "Table Text": "表格文字",
    "Table Header": "表头文字",
    "Equation": "公式",
    "Equation Number": "公式编号",
    "Code Block": "代码块",
    "List Bullet": "无序列表",
    "List Number": "有序列表",
    "Quote": "引用块",
    "Keywords": "关键词",
    "TOC Heading": "目录标题",
    "TOC 1": "目录一级",
    "TOC 2": "目录二级",
    "TOC 3": "目录三级",
    "Bibliography": "文献条目",
    "Citation": "文献引用标注",
    "Cover Title": "封面标题",
    "Cover Subtitle": "封面副标题",
    "Cover Field": "封面字段",
    "Cover Date": "封面日期",
    "Header": "页眉",
    "Footer": "页脚",
}

BODY_MD = """# 概述 {#sec:overview}

本章说明验收对象的范围，测试方法参照文献[@T1]。

## 对象 {#sec:object}

系统构成如图所示。

![系统构成](../assets/pic.png){#fig:arch width=60mm}

## 范围 {#sec:scope}

| 序号 | 项目 | 依据 |
|:---:|:---|:---|
| 1 | 外观检查 | 验收大纲 |
| 2 | 功能测试 | 验收大纲 |
: 验收范围 {#tab:scope}

范围见表[@tab:scope]。

```
set_speed(10)
set_speed(20)
```
"""

ABSTRACT_MD = """本报告给出验收范围与测试方法。

**关键词**：验收；测试
"""

APPENDIX_MD = """# 验收记录 {#app:records}

本附录给出验收记录的空白表格。

| 序号 | 检查项 | 结果 |
|:---:|:---|:---:|
| 1 | 外观 | |
| 2 | 接线 | |
: 验收记录表 {#tab:records}
"""


def renamed_spec() -> dict:
    """内置基准模板规格，样式全部改名（based_on / next / 页眉页脚引用一并改）。"""
    text = (importlib.resources.files("docxmgr.data.templates") / "zh-base.toml").read_text(
        encoding="utf-8"
    )
    spec = tomllib.loads(text)

    def rn(name: str) -> str:
        return RENAMES.get(name, name)

    for s in spec["styles"]:
        assert s["name"] in RENAMES, f"基准模板多了一个没登记改名的样式 {s['name']!r}"
        s["name"] = rn(s["name"])
        for key in ("based_on", "next"):
            if key in s:
                s[key] = rn(s[key])
    spec["header"]["style"] = rn(spec["header"]["style"])
    spec["footer"]["style"] = rn(spec["footer"]["style"])
    # build_docx 吃的是补过默认值的规格（命令行经 load_spec；这里照样补）
    from docxmgr.template.spec import TEMPLATE_SCHEMA

    assert not TEMPLATE_SCHEMA.validate(spec), TEMPLATE_SCHEMA.validate(spec)
    TEMPLATE_SCHEMA.apply_defaults(spec)
    return spec


def renamed_styles() -> dict[str, str]:
    """内置 profile 的 [styles]（语义键 → 样式名），值全部换成中文名。"""
    text = (
        importlib.resources.files("docxmgr.data.profiles") / "zh-technical-report.toml"
    ).read_text(encoding="utf-8")
    styles = tomllib.loads(text)["styles"]
    out = {key: RENAMES.get(name, name) for key, name in styles.items()}
    assert all(v in RENAMES.values() for v in out.values()), out
    return out


def tiny_png(width: int = 600, height: int = 450) -> bytes:
    """纯色 PNG（够大，不触发分辨率警告）。"""
    raw = b"".join(b"\x00" + bytes((30, 90, 200)) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def profile_toml(*, extra: str = "") -> str:
    styles = "".join(f'"{k}" = "{v}"\n' for k, v in renamed_styles().items())
    return (
        'schema_version = 1\n\n[profile]\nid = "renamed-styles"\nversion = "0.1.0"\n'
        'title = "改了样式名的基线"\nextends = "zh-technical-report"\n\n'
        f"[styles]\n{styles}\n{extra}"
    )


def make_renamed_project(root: Path, *, profile_extra: str = "", body: str = BODY_MD) -> Path:
    """一个样式名全是中文的小项目：模板、profile、清单、正文、图片、文献都现写。"""
    root.mkdir(parents=True, exist_ok=True)
    (root / "templates").mkdir(exist_ok=True)
    (root / "assets").mkdir(exist_ok=True)
    for sub in ("body", "front", "appendix"):
        (root / sub).mkdir(exist_ok=True)
    spec = renamed_spec()
    (root / "templates" / "base.toml").write_text(tomli_w.dumps(spec), encoding="utf-8")
    sha = build_docx(spec, root / "templates" / "base.docx")
    (root / "profile.toml").write_text(profile_toml(extra=profile_extra), encoding="utf-8")
    (root / "assets" / "pic.png").write_bytes(tiny_png())
    (root / "assets.toml").write_text(
        'schema_version = 1\n\n[[assets]]\nid = "fig-arch"\npath = "assets/pic.png"\n'
        'license = "proprietary"\nsource = "self-drawn"\nprivacy = "internal"\n',
        encoding="utf-8",
    )
    (root / "references.toml").write_text(
        'schema_version = 1\n\n[[references]]\nkey = "T1"\ntype = "M"\nauthors = ["甲乙"]\n'
        'title = "测试方法"\npublisher = "出版社"\nyear = 2020\n',
        encoding="utf-8",
    )
    (root / "body" / "01_overview.md").write_text(body, encoding="utf-8")
    (root / "front" / "abstract.md").write_text(ABSTRACT_MD, encoding="utf-8")
    (root / "appendix" / "a_checklist.md").write_text(APPENDIX_MD, encoding="utf-8")
    (root / "document.toml").write_text(
        'schema_version = 1\n\n[project]\nid = "renamed"\ntitle = "改名模板样例"\nlanguage = "zh-CN"\n\n'
        '[profile]\npath = "profile.toml"\n\n[template]\npath = "templates/base.docx"\n'
        f'sha256 = "{sha}"\nspec = "templates/base.toml"\n\n[meta]\ntitle = "改名模板样例"\n'
        'subtitle = "验收"\nauthor = "测试组"\n\n[assets]\nmanifest = "assets.toml"\n'
        'root = "assets"\npath_base = "file"\n\n[references]\nfile = "references.toml"\n\n'
        '[[parts]]\nrole = "cover"\n\n[[parts]]\nrole = "abstract"\nid = "abstract"\n'
        'source = "front/abstract.md"\n\n[[parts]]\nrole = "toc"\n\n[[parts]]\nrole = "body"\n'
        'id = "ch-overview"\nsource = "body/01_overview.md"\n\n[[parts]]\nrole = "bibliography"\n\n'
        '[[parts]]\nrole = "appendix"\nid = "app-records"\nsource = "appendix/a_checklist.md"\n'
        'label = "A"\n',
        encoding="utf-8",
    )
    return root


def load(root: Path):
    """加载项目并解析源稿（verify_docx 要的两个入参）。断言项目本身没有配置 error。"""
    from docxmgr.md.parser import parse_markdown

    c = Collector()
    proj = load_project(root, c)
    assert proj is not None
    cfg_errors = [d.format_text() for d in c.items if d.severity == "error"]
    assert not cfg_errors, cfg_errors
    docs = []
    for part in proj.manifest.parts:
        if part.source and (root / part.source).is_file():
            docs.append(
                (
                    part,
                    parse_markdown(
                        (root / part.source).read_bytes().decode("utf-8"), file=part.source
                    ),
                )
            )
    return proj, docs


def build(root: Path, out: Path) -> Path:
    from docxmgr.render.document import build_project

    proj, _ = load(root)
    c = Collector()
    result = build_project(proj, out_docx=out, collector=c)
    errors = [d.format_text() for d in c.items if d.severity == "error"]
    assert result.docx_path is not None and not errors, errors
    return out


def verify(docx: Path, root: Path, **kw) -> Collector:
    from docxmgr.verify import verify_docx

    proj, docs = load(root)
    c = Collector()
    verify_docx(docx, proj, docs, c, **kw)
    return c


def zip_parts(docx: Path, prefix: str) -> list[str]:
    """产物里某个目录下的部件名（如 word/footer1.xml）。"""
    with zipfile.ZipFile(docx) as z:
        return sorted(n for n in z.namelist() if n.startswith(prefix) and n.endswith(".xml"))


def rewrite_docx(src: Path, dst: Path, changes: dict[str, object]) -> Path:
    """把产物里若干部件的文本各经自己的改写函数改写后另存——反样都是这么造的。

    changes：部件名 → 改写函数。每个改写函数必须真的改了东西（没改到就断言失败，免得反样其实是金样）。
    """
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            fn = changes.get(item.filename)
            if fn is not None:
                text = fn(data.decode("utf-8"))
                assert text.encode("utf-8") != data, f"{item.filename}：改写函数没有改动任何内容"
                data = text.encode("utf-8")
            zout.writestr(item, data)
    return dst


def synth_pdf(path: Path, pages: list[list[tuple[str, str, float]]]) -> Path:
    """合成 PDF。每页是一串 (字体基名, 文字, 距页顶的磅数)，A4 竖版。

    文字只能是 ASCII（没嵌字体、没有 ToUnicode，pdfium 取不出中文）；距页顶 < 上边距的是页眉，
    > 页高 − 下边距的是页脚——测试里页边距按 20 mm（56.7 磅）算。
    """
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    w = PdfWriter()
    fonts: dict[str, str] = {}
    for lines in pages:
        page = w.add_blank_page(width=595, height=842)
        res: dict = {}
        cmds = []
        for base, text, top in lines:
            if base not in fonts:
                fonts[base] = f"/F{len(fonts) + 1}"
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/" + base),
                }
            )
            res[NameObject(fonts[base])] = font
            cmds.append(f"BT {fonts[base]} 12 Tf 72 {842 - top:.1f} Td ({text}) Tj ET")
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject(res)}
        )
        stream = DecodedStreamObject()
        stream.set_data("\n".join(cmds).encode("ascii"))
        page[NameObject("/Contents")] = w._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        w.write(f)
    return path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
