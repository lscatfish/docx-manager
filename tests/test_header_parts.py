"""页眉：每节的 {{part}} 各自替换，不能被"链接到上一节"吞掉；{{chapter}} 渲染成 STYLEREF 域。

真实项目 5 章各开新节（roles.body.section = "new"），产物里页眉全是目录那节的 "toc"：python-docx 新节默认
is_linked_to_previous=True，section.header.paragraphs 拿到的是共享的那份——第一次替换后 {{part}} 就没了，
后面的章再也匹配不上。
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project


def _headers(docx: Path) -> dict[str, str]:
    z = zipfile.ZipFile(docx)
    out = {}
    for n in sorted(z.namelist()):
        if n.startswith("word/header") and n.endswith(".xml"):
            x = z.read(n).decode("utf-8")
            out[n] = re.sub(r"<[^>]+>", "", x).strip()
    return out


def _header_texts_per_section(docx: Path) -> list[str]:
    """按文档顺序取每节页眉的文字（跟随引用，不断链）。"""
    from docx import Document

    d = Document(str(docx))
    out = []
    for sec in d.sections:
        hf = sec.header
        txt = " ".join(p.text for p in hf.paragraphs).strip()
        instr = " ".join(
            it.text or ""
            for p in hf.paragraphs
            for it in p._p.iter(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}instrText"
            )
        )
        out.append((txt, instr.strip()))
    return out


def test_each_section_header_gets_its_own_part_title(tmp_path: Path):
    """样例有 cover / abstract / toc / body / appendix 多节：每节页眉的 {{part}} 各自替换成自己的标题。"""
    root = init_project(tmp_path, title="页眉分节")
    assert _run(["-C", str(root), "build"]) == 0
    docx = next((root / "build").glob("*.docx"))
    hs = _header_texts_per_section(docx)
    assert len(hs) >= 4, hs
    texts = [t for t, _ in hs]
    assert not any("{{part}}" in t for t in texts), texts
    # 页眉里不能出现给机器看的部件 id（以前 5 章的页眉全是目录那节的 "toc"）
    manifest_ids = re.findall(
        r'^id = "([^"]+)"', (root / "document.toml").read_text(encoding="utf-8"), re.M
    )
    for t in texts:
        for pid in manifest_ids:
            assert t != pid, (t, pid)


def test_chapter_placeholder_becomes_styleref_field(tmp_path: Path):
    """模板页眉写 {{chapter}} → 替换成该部件第一个一级标题的文字（每章开新节；不用 STYLEREF 域）。"""
    root = init_project(tmp_path, title="章页眉")
    spec = root / "templates" / "base.toml"
    t = spec.read_text(encoding="utf-8")
    assert t.count('right = "{{part}}"') == 1, t[:400]
    spec.write_text(
        t.replace('right = "{{part}}"', 'right = "{{chapter}}"'), encoding="utf-8", newline="\n"
    )
    import hashlib

    # 模板规格改了要重新生成母版并更新清单里的 sha。
    # template build 的相对路径按 cwd 解析（-C 不管它，与 build / lint 不一致）——这里用绝对路径
    assert (
        _run(
            [
                "-C",
                str(root),
                "template",
                "build",
                str(root / "templates" / "base.toml"),
                "-o",
                str(root / "templates" / "base.docx"),
            ]
        )
        == 0
    )
    m = (root / "document.toml").read_text(encoding="utf-8")
    sha = hashlib.sha256((root / "templates" / "base.docx").read_bytes()).hexdigest()
    # 清单里 sha256 在 spec 之前（见骨架 document.toml.tmpl）
    m, n = re.subn(r'sha256 = "[0-9a-f]{64}"', f'sha256 = "{sha}"', m, count=1)
    assert n == 1, m[:600]
    (root / "document.toml").write_text(m, encoding="utf-8", newline="\n")
    assert _run(["-C", str(root), "build"]) == 0
    docx = next((root / "build").glob("*.docx"))
    hs = _header_texts_per_section(docx)
    instrs = " ".join(i for _, i in hs)
    # 不用 STYLEREF 域（样式名要和 Word 运行时的本地化名一致，中英文 Word 不通用）：
    # {{chapter}} 直接替换成该部件第一个一级标题的文字
    assert "STYLEREF" not in instrs, instrs
    texts = [t for t, _ in hs]
    assert not any("{{chapter}}" in t for t in texts), texts
    h1 = next(
        ln[2:].split("{#")[0].strip()
        for f in sorted((root / "body").glob("*.md"))
        for ln in f.read_text(encoding="utf-8").splitlines()
        if ln.startswith("# ")
    )
    assert any(h1 in t for t in texts), (h1, texts)
