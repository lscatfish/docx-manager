"""图表题注的书签只包编号 run，不包整个题注段。

正文写 `[@fig:x]（a）中`，期望显示 `图1.2（a）中`；以前书签包整段，REF 域回显 `图1.2 某某整机模型与原型实物（a）中`
——把题注文字也带进了正文（真实项目用眼睛看 PDF 才发现）。公式早就是只包编号 run。

断言直接看**书签范围**（不绕 REF 域）：样例里没有 [@fig] 引用，第一版测试经 REF 域断言直接绿——没有检验力。
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project


def _bookmark_ranges(docx: Path) -> dict[str, str]:
    """书签名 → 书签包住的文字。"""
    z = zipfile.ZipFile(docx)
    doc = z.read("word/document.xml").decode("utf-8")
    out = {}
    for m in re.finditer(
        r'<w:bookmarkStart [^>]*w:id="(\d+)"[^>]*w:name="(_Ref_(?:fig|tab)[^"]*)"[^>]*/>', doc
    ):
        bid, name = m.groups()
        end = re.search(rf'<w:bookmarkEnd w:id="{bid}"/>', doc[m.end() :])
        if end:
            out[name] = "".join(
                re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", doc[m.end() : m.end() + end.start()])
            )
    return out


def test_caption_bookmark_wraps_only_the_number(tmp_path: Path):
    root = init_project(tmp_path, title="题注书签")
    assert _run(["-C", str(root), "build"]) == 0
    docx = next((root / "build").glob("*.docx"))
    bm = _bookmark_ranges(docx)
    assert bm, "样例里没有带 ID 的图表题注"
    for name, text in bm.items():
        # 附录里是"附表A.1" / "图A.1"
        assert re.fullmatch(r"(?:附)?[图表][0-9A-Z]+\.[0-9]+ ?", text), (name, text)
