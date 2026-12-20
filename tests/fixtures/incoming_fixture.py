"""基于本项目 build 出的 docx 注入修订 / 批注，做一份"能对上基线锚点"的合成来稿。

形态按 docs/stage-5/survey-revisions.md 记录的真实来稿：
  替换 = 普通前缀 run + <w:del>旧</w:del> + <w:ins>新</w:ins> + 普通后缀 run（被替换的文字在 del 里，
  不在普通 run 里）；插入段 = 整段在 <w:ins> 里；批注 = commentRangeStart/End + commentReference。
内容全是合成的。空的部件（delete_text / replace_with / insert_text / comment_text 为空）不生成。
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
AUTHOR = "审阅人"


def _t(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def inject(
    src_docx: Path,
    dst: Path,
    *,
    after_bookmark: str = "_Ref_sec_overview",
    original_text: str = "这一段",
    suffix: str = "",
    delete_text: str = "应被替换的旧句",
    replace_with: str = "替换后的新句",
    insert_text: str = "这是审阅人新加的一句。",
    comment_text: str = "这句需要补依据。",
    comment_anchor_text: str = "这一段的论据不够。",
    format_text: str = "",  # 给了就生成一个纯格式修订段（文字没变，只是加粗）
) -> Path:
    """在 after_bookmark 所在段落之后插入：替换段（可选）、插入段（可选）、带批注的段（可选）。"""
    with zipfile.ZipFile(src_docx) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    doc = parts["word/document.xml"].decode("utf-8")
    m = re.search(rf'<w:bookmarkStart [^>]*w:name="{re.escape(after_bookmark)}"', doc)
    assert m, f"审阅稿里没有书签 {after_bookmark}"
    p_end = doc.index("</w:p>", m.start()) + len("</w:p>")

    paras = []
    if delete_text or replace_with:
        paras.append(
            "<w:p>"
            + (_t(original_text) if original_text else "")
            + f'<w:del w:id="900" w:author="{AUTHOR}" w:date="2026-12-20T10:00:00Z"><w:r><w:delText>{delete_text}</w:delText></w:r></w:del>'
            + f'<w:ins w:id="901" w:author="{AUTHOR}" w:date="2026-12-20T10:00:01Z"><w:r><w:t>{replace_with}</w:t></w:r></w:ins>'
            + (_t(suffix) if suffix else "")
            + "</w:p>"
        )
    if insert_text:
        paras.append(
            "<w:p>"
            + f'<w:ins w:id="902" w:author="{AUTHOR}" w:date="2026-12-20T10:00:02Z"><w:r><w:t>{insert_text}</w:t></w:r></w:ins>'
            + "</w:p>"
        )
    if format_text:
        paras.append(
            "<w:p>"
            f'<w:r><w:rPr><w:b/><w:rPrChange w:id="960" w:author="{AUTHOR}" w:date="2026-12-20T10:00:04Z">'
            '<w:rPr><w:b w:val="0"/></w:rPr></w:rPrChange></w:rPr>'
            f"<w:t>{format_text}</w:t></w:r></w:p>"
        )
    if comment_text:
        paras.append(
            "<w:p>"
            '<w:commentRangeStart w:id="950"/>'
            + _t(comment_anchor_text)
            + '<w:commentRangeEnd w:id="950"/><w:r><w:commentReference w:id="950"/></w:r>'
            + "</w:p>"
        )
    doc = doc[:p_end] + "".join(paras) + doc[p_end:]
    parts["word/document.xml"] = doc.encode("utf-8")

    if comment_text:
        parts["word/comments.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:comments xmlns:w="{W}">'
            f'<w:comment w:id="950" w:author="{AUTHOR}" w:date="2026-12-20T10:00:03Z" w:initials="审阅人真名">'
            "<w:p><w:r><w:annotationRef/></w:r><w:r>"
            f"<w:t>{comment_text}</w:t></w:r></w:p></w:comment>"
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
    return inject(next((root / "build").glob("*.docx")), dst, **kw)


__all__ = ["inject", "make_incoming"]
