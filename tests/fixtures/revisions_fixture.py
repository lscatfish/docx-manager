"""合成一份带修订与批注的 docx（不碰任何真实来稿；内容全是合成的）。

结构按 docs/stage-5/survey-revisions.md 记录的真实形态拼：
  w:ins → w:r → w:t；w:del → w:r → w:delText；自闭合 <w:del/>（段落合并）；
  commentRangeStart/End + commentReference；comments.xml 的 w:comment（带 w:initials）。
"""

import zipfile
from pathlib import Path

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _p(inner: str, pid: str = "") -> str:
    return f"<w:p {pid}>{inner}</w:p>"


def _run(t: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{t}</w:t></w:r>'


def _ins(t: str, i: int) -> str:
    return f'<w:ins w:id="{i}" w:author="甲" w:date="2026-12-19T14:24:00Z"><w:r><w:t>{t}</w:t></w:r></w:ins>'


def _del(t: str, i: int) -> str:
    return (
        f'<w:del w:id="{i}" w:author="甲" w:date="2026-12-19T14:23:00Z">'
        f"<w:r><w:delText>{t}</w:delText></w:r></w:del>"
    )


def _bm(name: str, i: int) -> str:
    return f'<w:bookmarkStart w:id="{i}" w:name="{name}"/><w:bookmarkEnd w:id="{i}"/>'


def document_xml() -> str:
    body = "".join(
        [
            _p(_bm("_Ref_sec_overview", 1) + _run("一、概述") + _bm("_Ref_sec_overview_e", 2)),
            # 段落 2：替换（del 与 ins 之间隔着别的 run 与书签）
            _p(
                _run("本装置")
                + _del("采用旧算法", 10)
                + _run("，")
                + _bm("_Ref_fig_arch", 3)
                + _ins("采用新算法", 11)
                + _run("完成计算。")
            ),
            # 段落 3：只有插入
            _p(_run("结果如下。") + _ins("详见附录。", 12)),
            # 段落 4：只有删除
            _p(_run("多余的一句") + _del("应删去", 13) + _run("。")),
            # 段落 5：段落标记被删（自闭合 w:del 在 pPr 里）→ 与下一段合并
            _p(
                _run("上半句")
                + '<w:pPr><w:rPr><w:del w:id="14" w:author="甲" w:date="…"/></w:rPr></w:pPr>'
            ),
            _p(_run("下半句")),
            # 段落 6：纯格式修订（rPrChange），文字没变
            _p(
                '<w:r><w:rPr><w:b/><w:rPrChange w:id="15" w:author="甲" w:date="…">'
                '<w:rPr><w:b w:val="0"/></w:rPr></w:rPrChange></w:rPr>'
                "<w:t>只是加粗了</w:t></w:r>"
            ),
            # 段落 7：批注范围（跨两个 run）
            _p(
                '<w:commentRangeStart w:id="58"/>'
                + _run("这句逻辑")
                + _run("不连贯")
                + '<w:commentRangeEnd w:id="58"/><w:r><w:commentReference w:id="58"/></w:r>'
            ),
            # 段落 8：移动修订（样本外）
            _p(
                '<w:moveFrom w:id="20" w:author="甲" w:date="…"><w:r><w:delText>被移走的</w:delText></w:r></w:moveFrom>'
                '<w:moveTo w:id="21" w:author="甲" w:date="…"><w:r><w:t>被移来的</w:t></w:r></w:moveTo>'
            ),
            # 段落 9：表格单元格里的文字修订（常见小改动：照常登记，标 in_table）
            "<w:tbl><w:tr><w:tc>" + _p(_run("单元") + _ins("格内插入", 22)) + "</w:tc></w:tr>",
            # 段落 10：表格结构类修订（cellMerge）→ 待人工
            "<w:tr>"
            + '<w:tc><w:tcPr><w:cellMerge w:id="23" w:author="甲" w:date="…"/><w:vMerge w:val="restart"/></w:tcPr>'
            + _p(_run("合并后的单元"))
            + "</w:tc></w:tr></w:tbl>",
        ]
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f"<w:document {W}><w:body>{body}<w:sectPr/></w:body></w:document>"
    )


def comments_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f"<w:comments {W}>"
        '<w:comment w:id="58" w:author="甲" w:date="2026-12-19T13:47:00Z" w:initials="甲乙丙">'
        "<w:p><w:r><w:annotationRef/></w:r><w:r><w:t>句子之间缺乏衔接</w:t></w:r></w:p></w:comment>"
        "</w:comments>"
    )


def write_fixture(path: Path) -> Path:
    """写一份最小 docx（只有 document.xml / comments.xml / [Content_Types]）。"""
    ct = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
        "</Types>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("word/document.xml", document_xml())
        z.writestr("word/comments.xml", comments_xml())
    return path
