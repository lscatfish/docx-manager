"""基于本项目 build 出的 docx 注入修订 / 批注，做一份"能对上基线锚点"的合成来稿。

做法：读 build/ 的 docx，在某个 _Ref_ 书签所在的段落后面插入带 w:ins / w:del 的新段落，
并加一份 comments.xml。内容全是合成的。
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path


def inject(
    src_docx: Path,
    dst: Path,
    *,
    after_bookmark: str = "_Ref_sec_overview",
    insert_text: str = "这是审阅人新加的一句。",
    delete_text: str = "应被替换的旧句",
    replace_with: str = "替换后的新句",
    comment_text: str = "这句需要补依据。",
    original_text: str | None = None,
) -> Path:
    """在 after_bookmark 所在段落之后插入：一个替换段（del+ins）、一个插入段、一个带批注的段。

    original_text：若给，替换段的"现行文本"里保留它（模拟来稿里没改动的部分）。
    """
    with zipfile.ZipFile(src_docx) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    doc = parts["word/document.xml"].decode("utf-8")
    m = re.search(rf'<w:bookmarkStart [^>]*w:name="{re.escape(after_bookmark)}"', doc)
    assert m, f"审阅稿里没有书签 {after_bookmark}"
    # 找到该段落结束
    p_end = doc.index("</w:p>", m.start()) + len("</w:p>")
    keep = f"<w:r><w:t>{original_text}</w:t></w:r>" if original_text else ""
    new_paras = "".join(
        [
            "<w:p>",
            keep,
            f'<w:del w:id="900" w:author="审阅人" w:date="2026-12-20T10:00:00Z"><w:r><w:delText>{delete_text}</w:delText></w:r></w:del>',
            f'<w:ins w:id="901" w:author="审阅人" w:date="2026-12-20T10:00:01Z"><w:r><w:t>{replace_with}</w:t></w:r></w:ins>',
            "</w:p>",
            "<w:p>",
            f'<w:ins w:id="902" w:author="审阅人" w:date="2026-12-20T10:00:02Z"><w:r><w:t>{insert_text}</w:t></w:r></w:ins>',
            "</w:p>",
            "<w:p>",
            '<w:commentRangeStart w:id="950"/>',
            "<w:r><w:t>这一段的论据不够。</w:t></w:r>",
            '<w:commentRangeEnd w:id="950"/><w:r><w:commentReference w:id="950"/></w:r>',
            "</w:p>",
        ]
    )
    doc = doc[:p_end] + new_paras + doc[p_end:]
    parts["word/document.xml"] = doc.encode("utf-8")
    parts["word/comments.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:comment w:id="950" w:author="审阅人" w:date="2026-12-20T10:00:03Z" w:initials="审阅人真名">'
        f"<w:p><w:r><w:annotationRef/></w:r><w:r><w:t>{comment_text}</w:t></w:r></w:p></w:comment>"
        "</w:comments>"
    ).encode()
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if "comments+xml" not in ct:
        ct = ct.replace(
            "</Types>",
            '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/></Types>',
        )
        parts["[Content_Types].xml"] = ct.encode("utf-8")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return dst


def make_incoming(root: Path, dst: Path, **kw) -> Path:
    """用项目 build/ 里的 docx 做一份来稿（不改动 build/ 本身）。"""
    docx = next((root / "build").glob("*.docx"))
    return inject(docx, dst, **kw)


__all__ = ["inject", "make_incoming", "shutil"]
